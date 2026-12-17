import { css } from "lit";

export const styles = css`
  :host {
    all: initial;
    --ink: #1f1b24;
    --muted: #5a5561;
    --line: #8a8491;
    --soft: #f4f1f7;
    font: 400 1rem/1.5 system-ui, "Segoe UI", "Noto Sans", "Noto Sans Devanagari", sans-serif;
    color: var(--ink);
  }
  * { box-sizing: border-box; }
  button, textarea, select { font: inherit; color: inherit; }
  button { cursor: pointer; }
  :focus-visible { outline: 3px solid var(--p); outline-offset: 2px; }
  svg { width: 1.25rem; height: 1.25rem; fill: currentColor; flex: none; }
  .hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

  .launcher, .panel { position: fixed; z-index: 2147483000; right: 1rem; bottom: 1rem; }
  .left.launcher, .left.panel { right: auto; left: 1rem; }
  .launcher {
    display: flex; align-items: center; gap: 0.5rem; padding: 0.75rem 1.125rem; border: 2px solid #fff; border-radius: 2rem;
    background: var(--p); color: #fff; font-weight: 600; box-shadow: 0 4px 16px rgb(0 0 0 / 0.25);
  }
  .panel {
    display: flex; flex-direction: column; width: min(25rem, calc(100vw - 2rem)); height: min(40rem, calc(100dvh - 2rem));
    background: #fff; border: 1px solid var(--line); border-radius: 1rem; overflow: hidden; box-shadow: 0 8px 32px rgb(0 0 0 / 0.28);
    animation: rise 0.18s ease-out;
  }
  @keyframes rise { from { opacity: 0; transform: translateY(0.75rem); } }

  header { display: flex; align-items: center; gap: 0.5rem; padding: 0.625rem 0.75rem 0.625rem 1rem; background: var(--p); color: #fff; }
  header :focus-visible { outline-color: #fff; }
  h2 { font-size: 1.0625rem; margin: 0; flex: 1; }
  header select {
    max-width: 8rem; padding: 0.25rem; border: 1px solid #fff; border-radius: 0.375rem; background: #fff; color: var(--ink); font-size: 0.875rem;
  }
  .icon {
    display: grid; place-items: center; min-width: 2.5rem; min-height: 2.5rem; padding: 0; border: 0; border-radius: 0.5rem; background: none;
  }

  .log { flex: 1; min-height: 4rem; overflow-y: auto; padding: 1rem; overscroll-behavior: contain; }
  .log:focus-visible { outline-offset: -3px; }
  .log > * + * { margin-top: 0.875rem; }
  .user {
    margin-left: auto; width: fit-content; max-width: 85%; padding: 0.5rem 0.875rem; border-radius: 1rem 1rem 0.25rem;
    background: var(--p); color: #fff;
  }
  .user, .bot { overflow-wrap: anywhere; }
  p, ul, ol { margin: 0; }
  ul, ol { padding-left: 1.25rem; }
  .bot > * + *, .answer > * + * { margin-top: 0.5rem; }
  li + li { margin-top: 0.25rem; }
  .muted { color: var(--muted); font-size: 0.875rem; }
  a { color: var(--p); }
  .cite {
    display: inline-block; min-width: 1.5rem; margin-left: 0.1875rem; padding: 0 0.3rem; border: 1px solid var(--p); border-radius: 0.75rem;
    background: #fff; color: var(--p); font-size: 0.75rem; font-weight: 600; line-height: 1.375rem; text-align: center; text-decoration: none;
  }
  .cite:hover { background: var(--p); color: #fff; }
  h3 { margin: 0 0 0.25rem; font-size: 0.8125rem; font-weight: 600; color: var(--muted); }
  .sources { padding: 0.625rem 0.75rem; border-radius: 0.625rem; background: var(--soft); font-size: 0.875rem; }
  .sources ul { list-style: none; padding: 0; }
  .chips { display: flex; flex-wrap: wrap; gap: 0.5rem; }
  .chip {
    padding: 0.4375rem 0.75rem; border: 1px solid var(--p); border-radius: 1rem; background: #fff; color: var(--p);
    font-size: 0.875rem; text-align: left;
  }
  .chip:hover { background: var(--soft); }
  .rate { display: flex; align-items: center; flex-wrap: wrap; gap: 0.25rem; }
  .tools { display: flex; align-items: center; flex-wrap: wrap; gap: 0.25rem 0.75rem; }
  .rate .icon, .read { min-width: 2rem; min-height: 2rem; color: var(--muted); }
  .rate .icon[aria-pressed="true"], .read[aria-pressed="true"] { background: var(--p); color: #fff; }
  .rate svg, .read svg { width: 1.0625rem; height: 1.0625rem; }
  .rate svg.flip { transform: rotate(180deg); }
  .comment { display: grid; gap: 0.375rem; font-size: 0.875rem; }
  .comment .chip { justify-self: start; }
  textarea {
    width: 100%; padding: 0.5rem 0.75rem; border: 1px solid var(--line); border-radius: 0.625rem; background: #fff; resize: none;
  }

  form.ask { display: flex; align-items: flex-end; gap: 0.25rem; padding: 0.625rem 0.75rem 0.375rem; border-top: 1px solid #ddd8e2; }
  .ask .icon { color: var(--p); }
  .ask .send { background: var(--p); color: #fff; }
  .ask .send[aria-disabled="true"] { background: #6b6672; }
  .ask .on { background: #b3261e; color: #fff; }
  .note { padding: 0 1rem 0.625rem; font-size: 0.75rem; color: var(--muted); }

  @media (max-width: 30rem) {
    .panel, .left.panel { inset: 0; width: 100%; height: 100dvh; border: 0; border-radius: 0; }
  }
  /* Large text or a short screen: let the whole panel scroll so nothing is cut off. */
  @media (max-height: 24rem) {
    .panel { overflow-y: auto; }
    .log { flex: none; overflow: visible; }
  }
  @media (prefers-reduced-motion: reduce) {
    .panel { animation: none; }
  }
`;
