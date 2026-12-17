import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { readEvents } from "../src/api.js";
import { contrast, readable } from "../src/color.js";
import { mount, type AuSaathiWidget } from "../src/index.js";
import { STRINGS } from "../src/strings.js";
import { blocks, forSpeech, inline, isKeywords, safeHref, spoken } from "../src/text.js";

const sse = (...events: [string, unknown][]) => events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("");
const CITE = {
  n: 1, title: "Service Fees", url: "https://www.au.bank.in/service-fee", section: "AU Value > Debit Card", verified_at: "2026-12-08", source: "x" };
const ANSWER = sse(
  ["meta", { route: "info", lang: "hinglish" }],
  ["delta", { text: "Annual fee INR 349 hai [1]." }],
  ["citations", { citations: [CITE] }],
  ["done", { request_id: "0123456789ab", route: "info", lang: "hinglish", follow_ups: ["Minimum balance?"] }]);

test("text becomes citations, links and lists, never HTML", () => {
  expect(inline("Fee [1], see https://www.au.bank.in/x. Call 1800 26 66677")).toEqual([
    { type: "text", text: "Fee" }, { type: "cite", n: 1 }, { type: "text", text: ", see " },
    { type: "link", href: "https://www.au.bank.in/x", text: "au.bank.in/x" }, { type: "text", text: ". Call " },
    { type: "link", href: "tel:18002666677", text: "1800 26 66677" }]);
  expect(blocks("Steps:\n1. A\n\n2. B\n- c").map((b) => [b.type, b.items.length])).toEqual([["p", 1], ["ol", 2], ["ul", 1]]);
  expect(spoken("It is 349 [1][2].")).toBe("It is 349.");
  expect(safeHref("javascript:alert(1)")).toBe("#");
});

test("read-aloud text has no citation marks, web addresses or bullets", () => {
  expect(forSpeech("Block it now [1]:\n- In the AU 0101 app [2]\n- Call 1800 1200 1200\nSee https://www.au.bank.in/x [3].")).toBe(
    "Block it now: In the AU 0101 app. Call 1800 1200 1200. See.");
  expect(forSpeech("सालाना शुल्क INR 349 है [1]।")).toBe("सालाना शुल्क INR 349 है।");
});

test("short keywords are told apart from questions", () => {
  expect(["locker charges", "fd rates"].every(isKeywords)).toBe(true);
  expect(["fd rate kya hai", "How to pay?", "लॉकर कैसे लें"].some(isKeywords)).toBe(false);
});

test("any site colour keeps white text readable", () => {
  for (const c of ["#ffdd00", "#f58220", "#5b2483", "#fff", "nonsense"]) expect(contrast(readable(c), "#ffffff")).toBeGreaterThan(4.5);
  expect(readable("#5b2483")).toBe("#5b2483");
});

test("events survive being cut anywhere", async () => {
  const bytes = new TextEncoder().encode(sse(["delta", { text: "सालाना" }], ["delta", { text: "b" }]));
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      for (const b of bytes) c.enqueue(new Uint8Array([b]));
      c.close();
    },
  });
  const seen: unknown[] = [];
  for await (const e of readEvents(stream)) seen.push(e.data);
  expect(seen).toEqual([{ text: "सालाना" }, { text: "b" }]);
});

test("every language has every text", () => {
  for (const s of Object.values(STRINGS)) {
    expect(Object.keys(s)).toEqual(Object.keys(STRINGS.en));
    expect(s.questions).toHaveLength(4);
  }
});

// ---- the element

let widget: AuSaathiWidget;
let calls: { path: string; body: any; auth: string | null }[];
let chatReplies: Response[];
const $ = <T extends HTMLElement>(s: string) => widget.renderRoot.querySelector<T>(s)!;
const settle = () => new Promise((r) => setTimeout(r, 5));

beforeEach(() => {
  calls = [];
  chatReplies = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname;
    calls.push({ path, body: JSON.parse(init.body as string), auth: new Headers(init.headers).get("Authorization") });
    if (path === "/v1/session") return Response.json({ token: "t" + calls.length });
    if (path === "/v1/search") return Response.json({ results: [{ ...CITE, title: "Locker page", snippet: "" }] });
    if (path === "/v1/feedback") return new Response(null, { status: 204 });
    return chatReplies.shift() ?? new Response(ANSWER);
  });
  widget = mount({ api: "http://api.test", siteKey: "demo-public-key" });
});
afterEach(() => {
  widget.remove();
  vi.unstubAllGlobals();
});

test("nothing is requested until the chat is opened", async () => {
  await widget.updateComplete;
  expect(calls).toEqual([]);
  expect($(".launcher").textContent).toContain("Ask AU Saathi");
});

test("answers show citation chips, sources and follow-ups, and reach the live region", async () => {
  await widget.open();
  await widget.ask("debit card ki annual fee kitni hai");
  expect($(".answer").textContent).toContain("INR 349");
  expect($(".answer").getAttribute("lang")).toBe("hi-Latn");
  expect($<HTMLAnchorElement>(".cite").href).toBe(CITE.url);
  expect($(".cite").getAttribute("aria-label")).toContain("8 Dec 2026");
  expect($(".sources").textContent).toContain("AU Value > Debit Card");
  expect($(".bot .chip").textContent).toBe("Minimum balance?");
  expect($("[aria-live]").textContent).toContain("Annual fee INR 349 hai.");
  expect(calls.filter((c) => c.path === "/v1/session")).toHaveLength(1);
  expect(calls.some((c) => c.path === "/v1/search")).toBe(false);
});

test("keywords also show page links", async () => {
  await widget.open();
  await widget.ask("locker charges");
  await settle();
  expect($(".pages").textContent).toContain("Locker page");
});

test("an expired session is renewed once", async () => {
  chatReplies = [new Response("{}", { status: 401 })];
  await widget.ask("what is the fee");
  const chats = calls.filter((c) => c.path === "/v1/chat");
  expect(chats).toHaveLength(2);
  expect(chats[0].auth).not.toBe(chats[1].auth);
});

test("the rate limit message is shown in the visitor's language", async () => {
  widget.lang = "hi";
  chatReplies = [Response.json({ detail: { message: { en: "wait", hi: "रुकें" } } }, { status: 429 })];
  await widget.open();
  await widget.ask("शुल्क क्या है");
  expect($(".answer").textContent).toContain("रुकें");
  expect(calls.find((c) => c.path === "/v1/chat")!.body.lang).toBe("hi");
});

test("feedback sends the rating, then an optional comment", async () => {
  await widget.open();
  await widget.ask("what is the fee");
  $(".rate button:last-child").click();
  await settle();
  $<HTMLTextAreaElement>(".comment textarea").value = "wrong card";
  $(".comment").dispatchEvent(new Event("submit", { cancelable: true }));
  await settle();
  const sent = calls.filter((c) => c.path === "/v1/feedback").map((c) => [c.body.rating, c.body.comment]);
  expect(sent).toEqual([["down", ""], ["down", "wrong card"]]);
});

test("Escape closes the panel and Tab stays inside it", async () => {
  await widget.open();
  const last = $(".send");
  const first = $("select");
  last.focus();
  last.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true }));
  expect((widget.renderRoot as ShadowRoot).activeElement).toBe(first);
  first.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  await settle();
  expect($(".panel")).toBeNull();
  expect($(".launcher")).not.toBeNull();
});

test("the microphone is hidden when the browser cannot listen", async () => {
  await widget.open();
  expect($(".ask").querySelectorAll("button")).toHaveLength(1);
});

test("the read-aloud button is hidden when the browser cannot speak", async () => {
  vi.stubGlobal("speechSynthesis", undefined);
  await widget.open();
  await widget.ask("what is the fee");
  expect($(".read")).toBeNull();
});

test("read-aloud speaks the cleaned answer in a matching voice, and a second press stops it", async () => {
  const spoken: { text: string; lang: string; voice: unknown }[] = [];
  let cancels = 0;
  class Utterance {
    lang = ""; voice: unknown = null; onend: (() => void) | null = null; onerror: (() => void) | null = null;
    constructor(readonly text: string) {}
  }
  vi.stubGlobal("SpeechSynthesisUtterance", Utterance);
  vi.stubGlobal("speechSynthesis", {
    getVoices: () => [{ lang: "en-US" }, { lang: "en-IN", name: "India" }, { lang: "hi-IN", name: "Hindi" }],
    speak: (u: Utterance) => spoken.push({ text: u.text, lang: u.lang, voice: u.voice }),
    cancel: () => cancels++,
  });
  await widget.open();
  await widget.ask("debit card ki annual fee kitni hai");
  const button = () => $<HTMLButtonElement>(".read");
  expect(button().getAttribute("aria-label")).toBe(STRINGS.en.readAloud);
  expect(button().tagName).toBe("BUTTON"); // reachable and pressable from the keyboard
  button().click();
  await settle();
  expect(spoken).toEqual([{ text: "Annual fee INR 349 hai.", lang: "en-IN", voice: { lang: "en-IN", name: "India" } }]);
  expect(button().getAttribute("aria-pressed")).toBe("true");
  expect(button().getAttribute("aria-label")).toBe(STRINGS.en.stopReading);
  const before = cancels;
  button().click();
  await settle();
  expect(cancels).toBeGreaterThan(before);
  expect(spoken).toHaveLength(1);
  expect(button().getAttribute("aria-pressed")).toBe("false");

  chatReplies = [new Response(sse(["meta", { route: "info", lang: "hi" }], ["delta", { text: "शुल्क 349 है [1]।" }],
    ["citations", { citations: [CITE] }], ["done", { request_id: "1123456789ab", route: "info", lang: "hi", follow_ups: [] }]))];
  await widget.ask("शुल्क क्या है");
  widget.renderRoot.querySelectorAll<HTMLButtonElement>(".read")[1].click();
  await settle();
  expect(spoken[1]).toMatchObject({ text: "शुल्क 349 है।", lang: "hi-IN", voice: { lang: "hi-IN", name: "Hindi" } });
});
