import { useState } from "react";
import { call, useData, type ApiError, type TabProps } from "../api";
import { count, day, Loading, PageLink, percent, Section, shortUrl, Stat, Table, when } from "../parts";

interface Run {
  run_id: string; kind?: string; status: string; started_at: string; finished_at: string; duration_s?: number;
  error?: string; counts: Record<string, number>; pdf_links_not_fetched?: number;
}
interface Crawl {
  running: boolean; started_at: string | null; messages: string[]; last_success: Run | null; last_live: Run | null;
  known: number; held: number; by_type: { type: string; known: number; held: number }[];
  verified: Record<string, number>; sources: Record<string, number>; failures: { url: string; status: string; error: string }[];
}

const RESULT: Record<string, string> = {
  blocked: "Blocked by the website", error: "Failed", ok: "Finished", partial: "Finished, some pages failed", imported: "Loaded from saved pages",
};
const COUNTS: Record<string, string> = {
  new: "new", changed: "changed", unchanged: "unchanged", failed: "failed", soft_404: "redirected to the home page",
  repeat_file: "repeated files", removed: "removed", gone_from_sitemap: "no longer listed",
};

export function CrawlTab(props: TabProps) {
  const { data, error, load } = useData<Crawl>("crawl", props, (d) => (d?.running ? 2000 : undefined));
  const [problem, setProblem] = useState("");
  const [asking, setAsking] = useState(false);
  if (!data) return <Loading error={error} retry={load} />;
  const { last_live: live, last_success: good } = data;
  const snapshot = Object.keys(data.sources).some((s) => s.startsWith("audit-snapshot"));
  const refresh = async () => {
    setAsking(false);
    try {
      await call("crawl/refresh", {});
      setProblem("");
    } catch (e) {
      const status = (e as ApiError).status;
      setProblem(status === 409 ? "A crawl is already running."
        : status === 403 ? "Crawling is off: AU has not authorised crawling its website, so nothing was sent. The server's .env needs CRAWL_AUTHORISED=yes once AU allows it."
        : (e as Error).message);
    }
    await load();
  };
  return (
    <>
      {live?.status === "blocked" && !data.running && (
        <div className="notice bad">
          <strong>The website blocked the last crawl</strong> on {when(live.started_at)}. Cloudflare refused our requests, so the crawler stopped.
          Answers still use the pages we hold. The bank needs to allow our crawler.
          <p className="muted">{live.error}</p>
        </div>
      )}
      <div className="stats">
        <Stat label="Pages we hold" value={`${count(data.held)} of ${count(data.known)}`} note={`${percent(data.held, data.known)} of known pages`} />
        <Stat label="Last successful update" value={good ? when(good.finished_at) : "Never"} note={good ? RESULT[good.status] : undefined} />
        <Stat label="Pages checked on" value={Object.keys(data.verified).filter(Boolean).map(day).join(", ") || "–"}
          note={snapshot ? "From saved pages, not a live crawl" : undefined} />
        <Stat label="Failed or redirected" value={count(data.failures.length)} />
      </div>
      <div className="actions">
        {asking ? (
          <div className="notice">
            <p>This sends about one request a second to www.au.bank.in, for up to an hour. It stops by itself if the website blocks it.</p>
            <button className="primary" onClick={refresh}>Start the crawl</button> <button onClick={() => setAsking(false)}>Cancel</button>
          </div>
        ) : <button className="primary" disabled={data.running} onClick={() => setAsking(true)}>{data.running ? "Crawl running" : "Refresh now"}</button>}
        {problem && <p role="alert" className="bad">{problem}</p>}
      </div>
      {data.messages.length > 0 && (
        <Section title={data.running ? "Progress" : "Last refresh from this page"}>
          <ol className="log" aria-live="polite">{data.messages.map((m, n) => <li key={n}>{m}</li>)}</ol>
        </Section>
      )}
      {good && (
        <Section title="Last successful run">
          <p>{Object.entries(good.counts).map(([k, n]) => `${count(n)} ${COUNTS[k] ?? k}`).join(", ")}.
            {good.pdf_links_not_fetched ? ` ${count(good.pdf_links_not_fetched)} linked PDFs not downloaded yet.` : ""}</p>
        </Section>
      )}
      <Section title="Coverage by page type">
        <Table numbers label="Coverage by page type" head={["Page type", "Known", "Held", "Share"]}
          rows={data.by_type.map((t) => [t.type, count(t.known), count(t.held), percent(t.held, t.known)])} />
      </Section>
      <Section title="Failed or redirected pages">
        <Table label="Failed or redirected pages" head={["Page", "Problem"]}
          rows={data.failures.map((f) => [<PageLink url={f.url} title={shortUrl(f.url)} />,
            f.error || (f.status === "soft_404" ? "Redirects to the home page" : "Could not be loaded")])} />
      </Section>
    </>
  );
}
