import { StrictMode, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { clearToken, getToken, setToken } from "./api";
import { CrawlTab } from "./tabs/CrawlTab";
import { FeedbackTab } from "./tabs/FeedbackTab";
import { GapsTab } from "./tabs/GapsTab";
import { OpsTab } from "./tabs/OpsTab";
import { RadarTab } from "./tabs/RadarTab";
import { ScorecardTab } from "./tabs/ScorecardTab";
import "./style.css";

const TABS = [
  { id: "crawl", name: "Crawl", view: CrawlTab },
  { id: "radar", name: "Freshness and conflicts", view: RadarTab },
  { id: "gaps", name: "Content gaps", view: GapsTab },
  { id: "feedback", name: "Feedback", view: FeedbackTab },
  { id: "scorecard", name: "Scorecard", view: ScorecardTab },
  { id: "ops", name: "Operations", view: OpsTab },
];

function SignIn({ message, onDone }: { message: string; onDone: () => void }) {
  const [value, setValue] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setToken(value.trim());
    onDone();
  };
  return (
    <main className="signin">
      <h1>AU Saathi admin</h1>
      <form onSubmit={submit}>
        <label htmlFor="token">Admin token</label>
        <input id="token" type="password" autoComplete="off" required value={value} onChange={(e) => setValue(e.target.value)} />
        <p className="muted">This is ADMIN_TOKEN in the server's .env file. It is kept until you close this tab.</p>
        {message && <p role="alert" className="bad">{message}</p>}
        <button className="primary">Open dashboard</button>
      </form>
    </main>
  );
}

function App() {
  const [signedIn, setSignedIn] = useState(Boolean(getToken()));
  const [message, setMessage] = useState("");
  const [tab, setTab] = useState(() => TABS.find((t) => t.id === location.hash.slice(1))?.id ?? "crawl");
  const signOut = (why = "") => {
    clearToken();
    setMessage(why);
    setSignedIn(false);
  };
  if (!signedIn) return <SignIn message={message} onDone={() => { setMessage(""); setSignedIn(true); }} />;
  const current = TABS.find((t) => t.id === tab)!;
  return (
    <>
      <header>
        <strong>AU Saathi admin</strong>
        <nav aria-label="Sections">
          {TABS.map((t) => (
            <a key={t.id} href={`#${t.id}`} aria-current={t.id === tab ? "page" : undefined} onClick={() => setTab(t.id)}>{t.name}</a>
          ))}
        </nav>
        <button onClick={() => signOut()}>Sign out</button>
      </header>
      <main>
        <h1>{current.name}</h1>
        <current.view key={tab} onSignedOut={signOut} />
      </main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
