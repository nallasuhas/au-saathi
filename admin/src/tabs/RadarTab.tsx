import { useState } from "react";
import { useData, type TabProps } from "../api";
import { count, Loading, PageLink, Section, shortUrl, Stat, Table } from "../parts";

interface Page { url: string; title: string; flags: string[]; held: boolean; year?: string }
interface Radar {
  flagged: Page[]; campaigns: Page[]; facts: number; fee_pages: string[];
  conflicts: { product: string; label: string; values: { url: string; value: string }[] }[];
  card_fees: { card: string; fees: { fee: string; accounts: string[] }[] }[];
}

function flagText(flag: string): string {
  const [kind, year] = flag.split(":");
  if (kind === "mentions_old_year") return `Title mentions ${year}`;
  return { off_topic: "Not about banking", legacy: "Old fee page, kept out of answers" }[kind] ?? kind;
}
const held = (p: Page) => (p.held ? "Yes" : "No");
const FIRST = 15;

export function RadarTab(props: TabProps) {
  const { data, error, load } = useData<Radar>("radar", props);
  const [all, setAll] = useState(false);
  if (!data) return <Loading error={error} retry={load} />;
  const campaigns = all ? data.campaigns : data.campaigns.slice(0, FIRST);
  return (
    <>
      <div className="stats">
        <Stat label="Fee conflicts between pages" value={count(data.conflicts.length)} />
        <Stat label="Cards with more than one fee" value={count(data.card_fees.length)} />
        <Stat label="Old campaign pages" value={count(data.campaigns.length)} note="Still listed in the sitemap" />
        <Stat label="Old or off-topic pages" value={count(data.flagged.length)} />
      </div>
      <Section title="Fee conflicts between pages" note="The same product and charge with different figures on two pages.">
        {data.conflicts.length ? (
          <Table label="Fee conflicts between pages" head={["Product", "Charge", "What each page says"]}
            rows={data.conflicts.map((c) => [c.product, c.label,
              <ul>{c.values.map((v) => <li key={v.url}>{v.value}: <PageLink url={v.url} /></li>)}</ul>])} />
        ) : (
          <p>None in the {count(data.facts)} table rows we hold.{data.fee_pages.length === 1 && (
            <> All our account fees come from one page (<PageLink url={data.fee_pages[0]} />), so there is nothing to compare them with yet. This
              check becomes useful once the fee PDFs are downloaded.</>)}</p>
        )}
      </Section>
      <Section title="Same debit card, different annual fee" note="This can be intended, because fees depend on the account. Worth a check by the product team.">
        <Table label="Same debit card, different annual fee" head={["Card", "Annual fee and accounts"]}
          rows={data.card_fees.map((c) => [c.card, <ul>{c.fees.map((f) => <li key={f.fee}><b>{f.fee}</b>: {f.accounts.join(", ")}</li>)}</ul>])} />
      </Section>
      <Section title="Old or off-topic pages">
        <Table label="Old or off-topic pages" head={["Page", "Why", "Held"]}
          rows={data.flagged.map((p) => [<PageLink url={p.url} title={p.title || shortUrl(p.url)} />, p.flags.map(flagText).join(", "), held(p)])} />
      </Section>
      <Section title="Campaign pages from past years" note="The year comes from the page address.">
        <Table label="Campaign pages from past years" head={["Page", "Year", "Held"]}
          rows={campaigns.map((p) => [<PageLink url={p.url} />, p.year, held(p)])} />
        {data.campaigns.length > FIRST && <button onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${data.campaigns.length}`}</button>}
      </Section>
    </>
  );
}
