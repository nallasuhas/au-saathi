import { useData, type TabProps } from "../api";
import { count, Loading, percent, Section, Stat, Table, when } from "../parts";

interface Gaps {
  total: number; requests: number;
  topics: { topic: string; count: number; questions: { message: string; question: string; reasons: string[]; count: number; last: string }[] }[];
}

const REASON: Record<string, string> = {
  not_found: "No answer found", low_match: "Weak match", figure_stopped: "Unsupported figure stopped", error: "Technical error",
};

export function GapsTab(props: TabProps) {
  const { data, error, load } = useData<Gaps>("gaps", props);
  if (!data) return <Loading error={error} retry={load} />;
  const missing = data.topics.flatMap((t) => t.questions).filter((q) => q.reasons.includes("not_found")).length;
  return (
    <>
      <div className="stats">
        <Stat label="Questions to look at" value={count(data.total)} note={`${percent(data.total, data.requests)} of ${count(data.requests)} logged questions`} />
        <Stat label="Different questions with no answer" value={count(missing)} />
      </div>
      <p className="muted">Questions the assistant could not answer, or answered from pages that only loosely match. Benchmark runs are not counted.</p>
      {data.topics.length === 0 && <p>Nothing to look at yet.</p>}
      {data.topics.map((t) => (
        <Section key={t.topic} title={`${t.topic} (${count(t.count)})`}>
          <Table label={t.topic} head={["Question", "Why", "Times", "Last asked"]}
            rows={t.questions.map((q) => [
              <>{q.message}{q.question.toLowerCase() !== q.message.toLowerCase() && <small>{q.question}</small>}</>,
              q.reasons.map((r) => REASON[r] ?? r).join(", "), count(q.count), when(q.last)])} />
        </Section>
      ))}
    </>
  );
}
