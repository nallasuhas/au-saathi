import { LitElement, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { Api, ApiError, type Citation, type Lang, type PageLink } from "./api.js";
import { readable } from "./color.js";
import { listen, speak, speechSupported, voiceSupported } from "./speech.js";
import { BCP47, STRINGS, formatDate, type Strings } from "./strings.js";
import { styles } from "./styles.js";
import { blocks, forSpeech, isKeywords, safeHref, spoken, type Inline } from "./text.js";

export type LangChoice = Lang | "auto";

export interface WidgetOptions {
  /** Address of the AU Saathi API, such as https://saathi.example.com */
  api: string;
  /** Public key of this site. Not a secret. */
  siteKey: string;
  position?: "bottom-right" | "bottom-left";
  /** Hex colour. Darkened if white text on it would be hard to read. */
  primaryColor?: string;
  lang?: LangChoice;
}

interface Answer {
  text: string;
  lang: Lang;
  busy: boolean;
  cites: Citation[];
  pages: PageLink[];
  followUps: string[];
  requestId?: string;
  rating?: "up" | "down";
  commented?: boolean;
}
interface Turn {
  question: string;
  answer: Answer;
}

const icon = (d: string, cls = "") => html`<svg viewBox="0 0 24 24" aria-hidden="true" class=${cls}><path d=${d} /></svg>`;
const CHAT = "M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H9l-5 4v-4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z";
const CLOSE = "M18.3 4.3 12 10.6 5.7 4.3 4.3 5.7l6.3 6.3-6.3 6.3 1.4 1.4 6.3-6.3 6.3 6.3 1.4-1.4-6.3-6.3 6.3-6.3z";
const SEND = "M3 20.5v-6.7L13 12 3 10.2V3.5L22 12z";
const MIC =
  "M12 15a3.5 3.5 0 0 0 3.5-3.5v-6a3.5 3.5 0 0 0-7 0v6A3.5 3.5 0 0 0 12 15zm6-3.5a6 6 0 0 1-12 0H4a8 8 0 0 0 7 7.9V22h2v-2.6a8 8 0 0 0 7-7.9z";
const SPEAKER = "M3 9v6h4l5 5V4L7 9zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4zM14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z";
const STOP = "M6 6h12v12H6z";
const THUMB = "M2 10h4v11H2zM8 21h9.5a2 2 0 0 0 2-1.6l1.5-7A2 2 0 0 0 19 10h-5.5l.8-4.2A2.3 2.3 0 0 0 12 3L8 9.5z";

export class AuSaathiWidget extends LitElement implements WidgetOptions {
  static override styles = styles;
  static override properties = {
    api: {},
    siteKey: { attribute: "site-key" },
    position: {},
    primaryColor: { attribute: "primary-color" },
    lang: {},
    isOpen: { state: true },
    turns: { state: true },
    draft: { state: true },
    live: { state: true },
    status: { state: true },
    stopListening: { state: true },
    reading: { state: true },
  };

  api = "";
  siteKey = "";
  position: "bottom-right" | "bottom-left" = "bottom-right";
  primaryColor = "#5b2483";
  override lang: LangChoice = "auto";

  private isOpen = false;
  private turns: Turn[] = [];
  private draft = "";
  private live: string[] = [];
  private status = "";
  private stopListening?: () => void;
  private reading?: Answer;
  private stopReading?: () => void;
  private client?: Api;
  private following = false;

  private get busy(): boolean {
    return this.turns[this.turns.length - 1]?.answer.busy ?? false;
  }

  private get uiLang(): Lang {
    if (this.lang in STRINGS) return this.lang as Lang;
    return document.documentElement.lang.startsWith("hi") ? "hi" : "en";
  }

  private get t(): Strings {
    return STRINGS[this.uiLang];
  }

  private get connection(): Api {
    return (this.client ??= new Api(this.api, this.siteKey));
  }

  // ---- open and close

  async open(): Promise<void> {
    this.isOpen = true;
    this.connection.start().catch(() => {}); // a problem is shown when the visitor asks something
    await this.updateComplete;
    this.input?.focus();
  }

  async close(): Promise<void> {
    this.stopListening?.();
    this.stopReading?.();
    this.isOpen = false;
    await this.updateComplete;
    this.renderRoot.querySelector<HTMLElement>(".launcher")?.focus();
  }

  private get input(): HTMLTextAreaElement | null {
    return this.renderRoot.querySelector(".ask textarea");
  }

  private onKeydown(e: KeyboardEvent): void {
    if (e.key === "Escape") {
      e.stopPropagation();
      void this.close();
    } else if (e.key === "Tab") {
      const all = this.renderRoot.querySelectorAll<HTMLElement>(
        ".panel a[href], .panel button, .panel select, .panel textarea, .panel [tabindex='0']");
      const active = (this.renderRoot as ShadowRoot).activeElement;
      const [first, last] = [all[0], all[all.length - 1]];
      if (active === (e.shiftKey ? first : last)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    }
  }

  // ---- asking

  async ask(question: string): Promise<void> {
    question = question.trim().slice(0, 1000);
    if (!question || this.busy) return;
    this.stopListening?.();
    this.stopReading?.();
    const client = this.connection;
    const answer: Answer = { text: "", lang: this.uiLang, busy: true, cites: [], pages: [], followUps: [] };
    this.turns = [...this.turns, { question, answer }];
    this.draft = "";
    this.status = "";
    this.live = [this.t.thinking];
    this.following = true;
    this.input?.focus(); // a chip that was pressed is about to disappear
    if (isKeywords(question)) {
      client.search(question).then(
        (pages) => {
          answer.pages = pages;
          this.requestUpdate();
        },
        () => {},
      );
    }
    try {
      for await (const { event, data } of client.chat(question, this.lang in STRINGS ? (this.lang as Lang) : undefined)) {
        if (event === "meta") answer.lang = data.lang;
        else if (event === "delta") {
          answer.text += data.text;
          this.live = [...this.live, spoken(data.text)];
        } else if (event === "citations") answer.cites = data.citations;
        else {
          answer.requestId = data.request_id;
          answer.followUps = data.follow_ups;
        }
        this.requestUpdate();
      }
      if (!answer.text) throw new Error("empty answer");
    } catch (e) {
      const known = e instanceof ApiError ? e : undefined;
      const text = known?.messages?.[this.uiLang] ?? (known?.status === 403 ? this.t.blocked : this.t.offline);
      answer.text += (answer.text ? "\n" : "") + text;
      this.live = [...this.live, text];
    }
    answer.busy = false;
    this.requestUpdate();
    await this.updateComplete;
    this.following = false;
  }

  private async rate(a: Answer, rating: "up" | "down", comment = ""): Promise<void> {
    a.rating = rating;
    a.commented ||= comment !== "";
    this.requestUpdate();
    try {
      await this.connection.feedback(a.requestId!, rating, comment);
      this.live = [this.t.thanks];
    } catch {
      this.status = this.t.offline;
    }
  }

  private toggleReading(a: Answer): void {
    const was = this.reading;
    this.stopReading?.();
    this.reading = this.stopReading = undefined;
    if (was === a) return;
    this.reading = a;
    this.stopReading = speak(forSpeech(a.text), a.lang === "hi" ? "hi-IN" : "en-IN", () => {
      if (this.reading === a) this.reading = this.stopReading = undefined;
    });
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    this.stopReading?.();
  }

  private toggleMic(): void {
    if (this.stopListening) return this.stopListening();
    this.status = this.t.listening;
    this.stopListening = listen(this.uiLang === "en" ? "en-IN" : "hi-IN", {
      text: (text) => (this.draft = text),
      error: () => (this.status = this.t.micError),
      end: () => {
        this.stopListening = undefined;
        if (this.status === this.t.listening) this.status = "";
        this.input?.focus();
      },
    });
  }

  // ---- rendering

  protected override willUpdate(changed: PropertyValues): void {
    if (changed.has("primaryColor")) this.style.setProperty("--p", readable(this.primaryColor));
  }

  /** While an answer arrives, keep its question in view. Afterwards the visitor scrolls freely. */
  protected override updated(): void {
    if (!this.following) return;
    const log = this.renderRoot.querySelector<HTMLElement>(".log");
    const questions = this.renderRoot.querySelectorAll<HTMLElement>(".user");
    const last = questions[questions.length - 1];
    if (log && last) log.scrollTop = last.offsetTop - log.offsetTop - 8;
  }

  private link(href: string, content: unknown, cls = "", label?: string): TemplateResult {
    const note = label ? nothing : html`<span class="hidden"> (${this.t.newTab})</span>`;
    return html`<a class=${cls} href=${safeHref(href)} target="_blank" rel="noopener" aria-label=${label ?? nothing}>${content}${note}</a>`;
  }

  private inline(parts: Inline[], a: Answer): unknown {
    return parts.map((p) => {
      if (p.type === "text") return p.text;
      if (p.type === "link") return p.href.startsWith("tel:") ? html`<a href=${p.href}>${p.text}</a>` : this.link(p.href, p.text);
      const c = a.cites.find((x) => x.n === p.n);
      if (!c) return nothing;
      const label = `${this.t.source} ${c.n}: ${c.title}, ${this.t.verified} ${formatDate(c.verified_at, this.uiLang)} (${this.t.newTab})`;
      return this.link(c.url, c.n, "cite", label);
    });
  }

  private answerText(a: Answer): unknown {
    return blocks(a.text).map((b) => {
      if (b.type === "p") return html`<p>${this.inline(b.items[0], a)}</p>`;
      const items = b.items.map((i) => html`<li>${this.inline(i, a)}</li>`);
      return b.type === "ul" ? html`<ul>${items}</ul>` : html`<ol start=${b.start ?? 1}>${items}</ol>`;
    });
  }

  private chips(title: string, questions: string[]): TemplateResult {
    return html`<div role="group" aria-label=${title}>
      <h3 aria-hidden="true">${title}</h3>
      <div class="chips">${questions.map((q) => html`<button class="chip" @click=${() => this.ask(q)}>${q}</button>`)}</div>
    </div>`;
  }

  private source(c: Citation): TemplateResult {
    const section = c.section && c.section !== c.title ? `${c.section} · ` : "";
    return html`<li>
      ${this.link(c.url, `${c.n}. ${c.title}`)}
      <div class="muted">${section}${this.t.verified} ${formatDate(c.verified_at, this.uiLang)}</div>
    </li>`;
  }

  private turn({ question, answer: a }: Turn, isLast: boolean): TemplateResult {
    const t = this.t;
    return html`<div class="user"><span class="hidden">${t.you}: </span>${question}</div>
      <div class="bot">
        ${a.text
          ? html`<div class="answer" lang=${BCP47[a.lang]}>${this.answerText(a)}</div>`
          : html`<p class="muted">${t.thinking}</p>`}
        ${a.cites.length
          ? html`<div class="sources"><h3>${t.sources}</h3><ul>${a.cites.map((c) => this.source(c))}</ul></div>`
          : nothing}
        ${a.pages.length
          ? html`<div class="sources pages"><h3>${t.pages}</h3><ul>${a.pages.map((p) => html`<li>${this.link(p.url, p.title)}</li>`)}</ul></div>`
          : nothing}
        ${a.requestId ? this.feedback(a) : nothing}
        ${isLast && a.followUps.length ? this.chips(t.followUps, a.followUps) : nothing}
      </div>`;
  }

  private feedback(a: Answer): TemplateResult {
    const t = this.t;
    const button = (rating: "up" | "down") => html`<button class="icon" aria-label=${t[rating]} title=${t[rating]}
      aria-pressed=${a.rating === rating} @click=${() => this.rate(a, rating)}>${icon(THUMB, rating === "down" ? "flip" : "")}</button>`;
    const submit = (e: Event) => {
      e.preventDefault();
      const comment = (e.currentTarget as HTMLElement).querySelector("textarea")!.value.trim();
      if (comment) void this.rate(a, a.rating!, comment);
    };
    const reading = this.reading === a;
    const readLabel = reading ? t.stopReading : t.readAloud;
    return html`<div class="tools">
        <div class="rate" role="group" aria-label=${t.helpful}>
          <span class="muted" aria-hidden="true">${a.rating ? t.thanks : t.helpful}</span>${button("up")}${button("down")}
        </div>
        ${voiceSupported() && !a.busy && a.text
          ? html`<button class="icon read" aria-label=${readLabel} title=${readLabel} aria-pressed=${reading}
              @click=${() => this.toggleReading(a)}>${icon(reading ? STOP : SPEAKER)}</button>`
          : nothing}
      </div>
      ${a.rating && !a.commented
        ? html`<form class="comment" @submit=${submit}>
            <label>${t.comment}<textarea rows="2" maxlength="1000"></textarea></label>
            <button class="chip">${t.sendComment}</button>
          </form>`
        : nothing}`;
  }

  private onInputKey(e: KeyboardEvent): void {
    if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    void this.ask(this.draft);
  }

  protected override render(): TemplateResult {
    const t = this.t;
    const side = this.position === "bottom-left" ? "left" : "";
    const lang = BCP47[this.uiLang];
    if (!this.isOpen) {
      return html`<button class="launcher ${side}" lang=${lang} aria-haspopup="dialog" @click=${this.open}>${icon(CHAT)}${t.open}</button>`;
    }
    const languages: [LangChoice, string, string][] = [
      ["auto", t.auto, lang], ["en", "English", "en"], ["hi", "हिन्दी", "hi"], ["hinglish", "Hinglish", "hi-Latn"]];
    const micLabel = this.stopListening ? t.stopListening : t.listen;
    return html`<section class="panel ${side}" lang=${lang} role="dialog" aria-modal="true" aria-labelledby="title" @keydown=${this.onKeydown}>
      <header>
        <h2 id="title">${t.title}</h2>
        <select aria-label=${t.language} @change=${(e: Event) => (this.lang = (e.target as HTMLSelectElement).value as LangChoice)}>
          ${languages.map(([value, name, code]) => html`<option value=${value} lang=${code} ?selected=${value === this.lang}>${name}</option>`)}
        </select>
        <button class="icon" aria-label=${t.close} title=${t.close} @click=${this.close}>${icon(CLOSE)}</button>
      </header>
      <div class="log" tabindex="0" role="region" aria-label=${t.conversation}>
        <p>${t.greeting}</p>
        ${this.turns.length
          ? this.turns.map((x, i) => this.turn(x, i === this.turns.length - 1))
          : this.chips(t.suggested, t.questions)}
      </div>
      <div class="hidden" aria-live="polite" aria-relevant="additions">${this.live.map((x) => html`<p>${x}</p>`)}</div>
      <form class="ask" @submit=${(e: Event) => { e.preventDefault(); void this.ask(this.draft); }}>
        <textarea rows="1" maxlength="1000" aria-label=${t.placeholder} placeholder=${t.placeholder} .value=${this.draft}
          @input=${(e: Event) => (this.draft = (e.target as HTMLTextAreaElement).value)} @keydown=${this.onInputKey}></textarea>
        ${speechSupported()
          ? html`<button type="button" class="icon ${this.stopListening ? "on" : ""}" aria-label=${micLabel} title=${micLabel}
              @click=${this.toggleMic}>${icon(MIC)}</button>`
          : nothing}
        <button class="icon send" aria-label=${t.send} title=${t.send} aria-disabled=${this.busy || !this.draft.trim()}>${icon(SEND)}</button>
      </form>
      <p class="note" role="status">${this.status || t.privacy}</p>
    </section>`;
  }
}
