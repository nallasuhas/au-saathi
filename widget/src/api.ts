export type Lang = "en" | "hi" | "hinglish";
export interface Citation {
  n: number;
  title: string;
  url: string;
  section: string;
  verified_at: string;
  source: string;
}
export interface PageLink {
  title: string;
  url: string;
  snippet: string;
  verified_at: string;
}
export type ChatEvent =
  | { event: "meta"; data: { route: string; lang: Lang } }
  | { event: "delta"; data: { text: string } }
  | { event: "citations"; data: { citations: Citation[] } }
  | { event: "done"; data: { request_id: string; route: string; lang: Lang; follow_ups: string[] } };

/** Carries wording from the API, such as the rate limit message, by language. */
export class ApiError extends Error {
  constructor(readonly status: number, readonly messages?: Partial<Record<Lang, string>>) {
    super(`AU Saathi API: ${status}`);
  }
}

/** Server-sent events from a fetch body. (EventSource cannot POST or send a token.) */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
    let end: number;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const part = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const event = /^event: (.+)$/m.exec(part)?.[1];
      const data = /^data: (.+)$/m.exec(part)?.[1];
      if (event && data) yield { event, data: JSON.parse(data) } as ChatEvent;
    }
    if (done) return;
  }
}

export class Api {
  private token?: Promise<string>;

  constructor(private readonly base: string, private readonly siteKey: string) {}

  private raw(path: string, body: unknown, token?: string): Promise<Response> {
    return fetch(this.base.replace(/\/$/, "") + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(60_000),
    });
  }

  private async fail(r: Response): Promise<never> {
    const body = await r.json().catch(() => null);
    throw new ApiError(r.status, body?.detail?.message);
  }

  /** Get a visitor token. It stays in memory: nothing is stored in the browser. */
  start(): Promise<string> {
    this.token ??= this.raw("/v1/session", { site_key: this.siteKey })
      .then(async (r) => (r.ok ? ((await r.json()).token as string) : this.fail(r)))
      .catch((e) => {
        this.token = undefined;
        throw e;
      });
    return this.token;
  }

  private async post(path: string, body: unknown): Promise<Response> {
    let r = await this.raw(path, body, await this.start());
    if (r.status === 401) {
      this.token = undefined; // expired: start again once
      r = await this.raw(path, body, await this.start());
    }
    return r.ok ? r : this.fail(r);
  }

  async *chat(message: string, lang?: Lang): AsyncGenerator<ChatEvent> {
    const r = await this.post("/v1/chat", { message, ...(lang ? { lang } : {}) });
    yield* readEvents(r.body!);
  }

  async search(query: string): Promise<PageLink[]> {
    return (await (await this.post("/v1/search", { query, limit: 4 })).json()).results;
  }

  async feedback(request_id: string, rating: "up" | "down", comment = ""): Promise<void> {
    await this.post("/v1/feedback", { request_id, rating, comment });
  }
}
