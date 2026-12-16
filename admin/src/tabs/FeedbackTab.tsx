import { useState } from "react";
import { call, useData, type TabProps } from "../api";
import { count, Loading, PageLink, Stat, Table, when } from "../parts";

interface Item { id: string; at: string; rating: "up" | "down"; comment: string; message: string; route: string; citations: string[]; reviewed: boolean }

export function FeedbackTab(props: TabProps) {
  const { data, error, load } = useData<{ items: Item[] }>("feedback", props);
  const [open, setOpen] = useState(true);
  const [problem, setProblem] = useState("");
  if (!data) return <Loading error={error} retry={load} />;
  const waiting = data.items.filter((i) => !i.reviewed);
  const shown = open ? waiting : data.items;
  const mark = async (i: Item) => {
    try {
      await call("feedback/review", { id: i.id, reviewed: !i.reviewed });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await load();
  };
  return (
    <>
      <div className="stats">
        <Stat label="Waiting for review" value={count(waiting.length)} />
        <Stat label="Helpful" value={count(data.items.filter((i) => i.rating === "up").length)} />
        <Stat label="Not helpful" value={count(data.items.filter((i) => i.rating === "down").length)} />
      </div>
      <label className="check"><input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} /> Only show feedback waiting for review</label>
      {problem && <p role="alert" className="bad">{problem}</p>}
      {shown.length === 0 ? <p>{data.items.length ? "Everything is reviewed." : "No feedback yet."}</p> : (
        <Table label="Feedback" head={["Question", "Rating", "Comment", "Sources shown", "When", "Review"]}
          rows={shown.map((i) => [
            i.message || "Not in the log", i.rating === "up" ? "Helpful" : "Not helpful", i.comment || "–",
            <ul>{[...new Set(i.citations)].map((u) => <li key={u}><PageLink url={u} /></li>)}</ul>, when(i.at),
            <button onClick={() => mark(i)} aria-label={`${i.reviewed ? "Reopen" : "Mark as reviewed"}: ${i.message}`}>{i.reviewed ? "Reopen" : "Mark as reviewed"}</button>])} />
      )}
    </>
  );
}
