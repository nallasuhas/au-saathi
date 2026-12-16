// Checks the built widget in real Chrome against the running API, and saves screenshots.
// Start the API and `npm run demo` first, then: npm run test:browser
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium, devices } from "playwright-core";

const PAGE = "http://localhost:5173/demo/index.html";
const SHOTS = fileURLToPath(new URL("../../docs/screenshots/", import.meta.url));
const QUESTION = "debit card annual fee kitna hai AU Value Savings Account mein?";
const axe = createRequire(import.meta.url).resolve("axe-core");
let failed = 0;
const check = (name, ok, detail = "") => {
  if (!ok) failed++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${detail === "" ? "" : `: ${detail}`}`);
};

mkdirSync(SHOTS, { recursive: true });
const browser = await chromium.launch({ channel: "chrome" });

async function open(options) {
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(() => {
    window.shift = 0;
    new PerformanceObserver((l) => l.getEntries().forEach((e) => (window.shift += e.value))).observe({ type: "layout-shift", buffered: true });
  });
  await page.goto(PAGE);
  await page.locator(".launcher").waitFor();
  return { context, page, errors };
}

async function scan(page, name) {
  await page.addScriptTag({ path: axe });
  const bad = await page.evaluate(async () =>
    (await window.axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] })).violations.map(
      (v) => `${v.id} (${v.nodes.length}) ${v.nodes[0].target.join(" ")}`));
  check(`no WCAG A or AA problems found by axe, ${name}`, bad.length === 0, bad.join("; "));
}

const focused = (page) =>
  page.evaluate(() => {
    const a = document.querySelector("au-saathi-widget").shadowRoot.activeElement;
    return a && (a.getAttribute("aria-label") || a.textContent.trim() || a.tagName);
  });
const ready = (page) => page.locator(".rate").last().waitFor({ timeout: 45_000 });

// Desktop, keyboard only
{
  const { context, page, errors } = await open({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
  check("no layout shift", (await page.evaluate(() => window.shift)) === 0);
  await page.evaluate(() => document.activeElement.blur());
  for (let i = 0; i < 6 && !(await focused(page)); i++) await page.keyboard.press("Tab");
  check("launcher is reachable by keyboard", (await focused(page)) === "Ask AU Saathi");
  await page.keyboard.press("Enter");
  await page.locator(".panel").waitFor();
  await page.waitForTimeout(300);
  check("focus moves to the question box", (await focused(page)) === "Type your question");
  check("microphone button is shown in Chrome", (await page.locator(".ask button").count()) === 2);
  await scan(page, "greeting");
  await page.keyboard.type(QUESTION);
  const start = Date.now();
  await page.keyboard.press("Enter");
  await page.locator(".answer").waitFor({ timeout: 45_000 });
  console.log(`     first words on screen after ${Date.now() - start} ms`);
  await ready(page);
  const text = await page.locator(".answer").innerText();
  check("answer has the right fee", text.includes("349"), text);
  check("citation goes to AU's fee page", (await page.locator(".cite").first().getAttribute("href")) === "https://www.au.bank.in/service-fee");
  await page.waitForTimeout(300);
  await page.screenshot({ path: SHOTS + "widget-desktop.png" });
  await scan(page, "answer");

  const seen = new Set();
  let inside = true;
  for (let i = 0; i < 30; i++) {
    await page.keyboard.press("Tab");
    const now = await focused(page);
    inside &&= now !== null;
    seen.add(now);
  }
  check("Tab stays in the panel and goes round", inside && seen.has("Close chat"), `${seen.size} stops`);
  await page.locator("[aria-label='Helpful']").click();
  await page.locator(".comment").waitFor();
  check("thumbs up is recorded", (await page.locator("[aria-label='Helpful']").getAttribute("aria-pressed")) === "true");
  await page.locator("select").selectOption("hi");
  check("language toggle changes the labels", (await page.locator(".ask textarea").getAttribute("placeholder")) === "अपना सवाल लिखें");
  await page.locator(".bot .chip").last().click();
  await page.waitForTimeout(100);
  await ready(page);
  await page.locator(".bot").nth(1).locator(".rate").waitFor({ timeout: 45_000 });
  console.log("     Hindi follow-up:", (await page.locator(".answer").last().innerText()).slice(0, 220));
  await page.keyboard.press("Escape");
  check("Escape closes and returns focus", (await focused(page)) === "AU Saathi से पूछें");
  check("no browser errors", errors.length === 0, errors.join("; "));
  await context.close();
}

// Keywords: links as well as an answer
{
  const { context, page } = await open({ viewport: { width: 1280, height: 800 } });
  await page.locator(".launcher").click();
  await page.locator(".ask textarea").fill("block debit card");
  await page.keyboard.press("Enter");
  await page.locator(".pages a").first().waitFor({ timeout: 30_000 });
  check("keywords show page links", (await page.locator(".pages a").count()) >= 2);
  await context.close();
}

// Mobile
{
  const { context, page, errors } = await open({ ...devices["Pixel 7"] });
  await page.locator(".launcher").tap();
  await page.waitForTimeout(300);
  const size = page.viewportSize();
  const box = await page.locator(".panel").boundingBox();
  check("panel fills a phone screen", box.width === size.width && Math.abs(box.height - size.height) < 2, `${box.width}x${box.height}`);
  await page.locator(".ask textarea").fill(QUESTION);
  await page.locator(".send").tap();
  await ready(page);
  await page.waitForTimeout(300);
  await page.screenshot({ path: SHOTS + "widget-mobile.png" });
  await scan(page, "mobile");
  check("no browser errors on mobile", errors.length === 0, errors.join("; "));
  await context.close();
}

// Text at 200%, and reduced motion
{
  const { context, page } = await open({ viewport: { width: 1280, height: 800 }, reducedMotion: "reduce" });
  await page.addStyleTag({ content: "html { font-size: 200% }" });
  await page.locator(".launcher").click();
  const cut = await page.evaluate(() => {
    const root = document.querySelector("au-saathi-widget").shadowRoot;
    const panel = root.querySelector(".panel").getBoundingClientRect();
    const off = [...root.querySelectorAll(".panel button, .panel select, .panel textarea")].filter((e) => {
      const r = e.getBoundingClientRect();
      return r.right > panel.right + 1 || r.left < panel.left - 1;
    });
    return { off: off.length, fits: panel.top >= 0 && panel.right <= innerWidth, log: root.querySelector(".log").clientHeight,
      motion: getComputedStyle(root.querySelector(".panel")).animationName };
  });
  check("nothing is cut off with text at 200%", cut.off === 0 && cut.fits && cut.log > 150, JSON.stringify(cut));
  check("no animation when reduced motion is on", cut.motion === "none");
  await context.close();
}

await browser.close();
console.log(failed ? `${failed} checks failed` : "all browser checks passed");
process.exit(failed ? 1 : 0);
