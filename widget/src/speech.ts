// The Web Speech API is missing from TypeScript's library, and from some browsers.
interface Recognition {
  lang: string;
  interimResults: boolean;
  onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
  onerror: () => void;
  onend: () => void;
  start(): void;
  stop(): void;
}

const scope = globalThis as unknown as Record<string, (new () => Recognition) | undefined>;
const find = () => scope.SpeechRecognition ?? scope.webkitSpeechRecognition;

export const speechSupported = (): boolean => find() !== undefined;

/** Listen for one question. Returns a function that stops early. */
export function listen(
  lang: "en-IN" | "hi-IN",
  on: { text: (t: string) => void; error: () => void; end: () => void },
): () => void {
  const r = new (find()!)();
  r.lang = lang;
  r.interimResults = true;
  r.onresult = (e) => on.text(Array.from(e.results, (x) => x[0].transcript).join(" "));
  r.onerror = on.error;
  r.onend = on.end;
  r.start();
  return () => r.stop();
}
