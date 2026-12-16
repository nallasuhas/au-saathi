import type { ReactNode } from "react";

export const count = (n: number) => n.toLocaleString("en-IN");
export const percent = (part: number, whole: number) => (whole ? `${((part / whole) * 100).toFixed(1)}%` : "–");
export const seconds = (ms: number | null) => (ms === null ? "–" : `${(ms / 1000).toFixed(1)} s`);
export const usd = (v: number) => `$${v < 0.1 ? v.toFixed(4) : v.toFixed(2)}`;
export const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
export const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
export const shortUrl = (url: string) => url.replace("https://www.au.bank.in", "") || "/";

export function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return <div className="stat"><span>{label}</span><strong>{value}</strong>{note && <small>{note}</small>}</div>;
}

export function Section({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  return <section><h2>{title}</h2>{note && <p className="muted">{note}</p>}{children}</section>;
}

/** The first column names the row. Other columns are right-aligned when `numbers` is set. */
export function Table({ head, rows, numbers = false, label }: { head: string[]; rows: ReactNode[][]; numbers?: boolean; label: string }) {
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={label}>
      <table className={numbers ? "numbers" : ""}>
        <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, n) => <tr key={n}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function PageLink({ url, title }: { url: string; title?: string }) {
  return <a href={url} target="_blank" rel="noreferrer">{title || shortUrl(url)}</a>;
}

export function Loading({ error, retry }: { error: string; retry: () => void }) {
  return error
    ? <div role="alert" className="notice bad">{error} <button onClick={retry}>Try again</button></div>
    : <p role="status" className="muted">Loading</p>;
}
