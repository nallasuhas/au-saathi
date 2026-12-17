export type Inline =
  | { type: "text"; text: string }
  | { type: "cite"; n: number }
  | { type: "link"; href: string; text: string };
export interface Block {
  type: "p" | "ul" | "ol";
  start?: number;
  items: Inline[][];
}

const TOKEN = /\s*\[(\d{1,2})\]|https:\/\/[^\s<>"]+|\b1800(?:[ -]?\d{2,5}){2}\b/g;

/** Split plain text into citations, links, toll-free numbers and text. Nothing is ever treated as HTML. */
export function inline(text: string): Inline[] {
  const out: Inline[] = [];
  let at = 0;
  for (const m of text.matchAll(TOKEN)) {
    let token = m[0];
    if (token.startsWith("https")) token = token.replace(/[.,;:!?)।]+$/, "");
    if (m.index > at) out.push({ type: "text", text: text.slice(at, m.index) });
    if (m[1]) out.push({ type: "cite", n: Number(m[1]) });
    else if (token.startsWith("https")) out.push({ type: "link", href: token, text: token.replace(/^https:\/\/(www\.)?/, "") });
    else out.push({ type: "link", href: "tel:" + token.replace(/\D/g, ""), text: token });
    at = m.index + token.length;
  }
  if (at < text.length) out.push({ type: "text", text: text.slice(at) });
  return out;
}

/** Paragraphs, bullet lists and numbered lists: the only layout the answers use. */
export function blocks(text: string): Block[] {
  const out: Block[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const bullet = /^[-•*]\s+(.+)/.exec(line);
    const numbered = /^(\d{1,2})[.)]\s+(.+)/.exec(line);
    const type = bullet ? "ul" : numbered ? "ol" : "p";
    const item = inline(bullet?.[1] ?? numbered?.[2] ?? line);
    const last = out[out.length - 1];
    if (last && type !== "p" && last.type === type) last.items.push(item);
    else out.push({ type, items: [item], ...(numbered ? { start: Number(numbered[1]) } : {}) });
  }
  return out;
}

/** What a screen reader should say: no citation marks. */
export const spoken = (text: string): string => text.replace(/\s*\[\d{1,2}\]/g, "").trim();

/** What read-aloud says: no citation marks, web addresses or list bullets. */
export const forSpeech = (text: string): string =>
  spoken(text)
    .replace(/https?:\/\/\S*[^\s.,;:!?)।]/g, "")
    .replace(/^\s*[-•*]\s+/gm, "")
    .replace(/\s*\n\s*/g, ". ")
    .replace(/\s*([:.,;])(?:\s*[:.,;])+/g, "$1")
    .replace(/\s+([.,;:!?।])/g, "$1")
    .replace(/\s{2,}/g, " ")
    .trim();

const QUESTION =
  /\?|\b(how|what|which|when|where|who|why|can|is|are|do|does|kaise|kya|kitn[aei]|kab|kahan|kaun)\b|कैसे|क्या|कितन|कब|कहाँ|कौन/i;

/** "locker charges" is a search, "how do I book a locker" is a question. */
export const isKeywords = (text: string): boolean => text.trim().split(/\s+/).length <= 3 && !QUESTION.test(text);

export const safeHref = (url: string): string => (/^https:\/\//.test(url) ? url : "#");
