import { useState } from "react";
import { useData, type TabProps } from "../api";
import { count, Loading, percent, seconds, Section, Stat, Table, usd } from "../parts";

interface Timing { requests: number; first_p50: number | null; first_p95: number | null; total_p50: number | null; total_p95: number | null; errors: number }
interface Ops extends Timing {
  tokens_in: number; tokens_out: number; cost: number; sessions: number; figures_dropped: number; fallbacks: number; busy: number;
  by_route: (Timing & { route: string; cost: number })[]; bucket: "hour" | "day"; over_time: { at: string; requests: number }[];
}

interface Live { breakers: Record<string, string>; answers_now: number; answers_limit: number | null; spend_today: number | null; spend_limit: number | null }
const STATE: Record<string, string> = { closed: "Working", open: "Paused after repeated failures", trial: "Being tried again" };

const ROUTE: Record<string, string> = {
  info: "Answered from pages", secure: "Needs login", not_found: "No answer found", ambiguous: "Asked for details", advice: "Investment advice declined",
  out_of_scope: "Off topic", blocked: "Attack refused", fraud: "Fraud help", otp_shared: "Shared a secret code", failed_transaction: "Failed payment help",
  complaint: "Complaint", lost_debit_card: "Lost debit card", lost_credit_card: "Lost credit card", lost_card: "Lost card",
  day_limit: "Daily spend limit: links only",
  busy: "Busy: links and helplines only",
  lost_card_and_phone: "Lost card and phone", lost_phone: "Lost phone",
};

const label = (at: string, bucket: Ops["bucket"]) =>
  bucket === "hour"
    ? new Date(`${at}:00:00Z`).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })
    : new Date(`${at}T00:00:00Z`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export function OpsTab(props: TabProps) {
  const [days, setDays] = useState(7);
  const { data, error, load } = useData<Ops>(`ops?days=${days}`, props);
  const live = useData<Live>("live", props, () => 10_000).data;
  if (!data) return <Loading error={error} retry={load} />;
  const most = Math.max(1, ...data.over_time.map((o) => o.requests));
  return (
    <>
      <p><label>Period <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
        <option value={1}>Last 24 hours</option><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option>
      </select></label></p>
      <div className="stats">
        <Stat label="Questions" value={count(data.requests)} note={`${count(data.sessions)} visits`} />
        <Stat label="First words, median" value={seconds(data.first_p50)} note={`95% within ${seconds(data.first_p95)}`} />
        <Stat label="Full answer, median" value={seconds(data.total_p50)} note={`95% within ${seconds(data.total_p95)}`} />
        <Stat label="Error rate" value={percent(data.errors, data.requests)} note={`${count(data.errors)} failed`} />
        <Stat label="Backup model used" value={percent(data.fallbacks, data.requests)} note={`${count(data.fallbacks)} answers, when the usual model stalled`} />
        <Stat label="Busy replies" value={percent(data.busy, data.requests)} note={`${count(data.busy)} visitors asked to try again`} />
        <Stat label="Cost per answer" value={data.requests ? usd(data.cost / data.requests) : "–"} note={`${usd(data.cost)} in total, estimated`} />
        <Stat label="Tokens per answer" value={data.requests ? count(Math.round((data.tokens_in + data.tokens_out) / data.requests)) : "–"}
          note={`${count(data.tokens_in)} in, ${count(data.tokens_out)} out`} />
      </div>
      {live && <Section title="Right now" note="Updates every 10 seconds. A paused service is skipped for a minute, then tried once.">
        <p>Answers being written: {count(live.answers_now)}{live.answers_limit ? ` of ${count(live.answers_limit)} at most` : ""}</p>
        {live.spend_limit !== null && live.spend_today !== null && <p>Model cost today: {usd(live.spend_today)} of {usd(live.spend_limit)}
          {live.spend_today >= live.spend_limit ? ". Limit reached: visitors get links only until midnight." : ""}</p>}
        {Object.keys(live.breakers).length > 0 && <Table label="Services" head={["Service", "State"]}
          rows={Object.entries(live.breakers).map(([name, state]) => [name, STATE[state] ?? state])} />}
      </Section>}
      <Section title={`Questions per ${data.bucket}`}>
        <ul className="hbars">
          {data.over_time.map((o) => (
            <li key={o.at} title={`${label(o.at, data.bucket)}: ${count(o.requests)} questions`}>
              <span>{label(o.at, data.bucket)}</span><i style={{ width: `${(o.requests / most) * 60}%` }} /><b>{count(o.requests)}</b>
            </li>))}
        </ul>
      </Section>
      <Section title="By kind of reply" note="Cost counts the answer and routing models. The search model is not included.">
        <Table numbers label="By kind of reply" head={["Reply", "Questions", "First words, median", "First words, 95%", "Full answer, median", "Cost"]}
          rows={data.by_route.map((r) => [ROUTE[r.route] ?? (r.route.startsWith("error") ? "Technical error" : r.route), count(r.requests),
            seconds(r.first_p50), seconds(r.first_p95), seconds(r.total_p50), usd(r.cost)])} />
      </Section>
    </>
  );
}
