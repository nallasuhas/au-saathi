import { useState } from "react";
import { useData, type TabProps } from "../api";
import { Loading, when } from "../parts";

interface Run { id: string; split: string; questions: number; at: string; systems: number; trial: boolean }

const SPLIT: Record<string, string> = { dev: "Development", hidden: "Held-back", all: "All" };
const name = (r: Run) =>
  `${SPLIT[r.split]} questions (${r.questions}), ${r.systems === 1 ? "our system" : `${r.systems} systems`}, ${when(r.at)}${r.trial ? ", trial" : ""}`;

function Card({ id, ...props }: TabProps & { id: string }) {
  const { data, error, load } = useData<{ html: string }>(`scorecards/${id}`, props);
  // The sandbox has no permissions: the page inside cannot run scripts or reach the dashboard.
  return data ? <iframe title="Benchmark scorecard" sandbox="" srcDoc={data.html} /> : <Loading error={error} retry={load} />;
}

export function ScorecardTab(props: TabProps) {
  const { data, error, load } = useData<{ runs: Run[] }>("scorecards", props);
  const [chosen, setChosen] = useState("");
  if (!data) return <Loading error={error} retry={load} />;
  if (!data.runs.length) return <p>No benchmark results yet. Run: python -m eval.run --split dev</p>;
  const id = chosen || data.runs[0].id;
  return (
    <>
      <p><label>Benchmark run <select value={id} onChange={(e) => setChosen(e.target.value)}>
        {data.runs.map((r) => <option key={r.id} value={r.id}>{name(r)}</option>)}
      </select></label></p>
      <Card key={id} id={id} {...props} />
    </>
  );
}
