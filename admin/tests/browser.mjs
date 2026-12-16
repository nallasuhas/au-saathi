// Checks the built dashboard in real Chrome against the running API, and saves a screenshot of each tab.
// Start the API with ADMIN_TOKEN set and `npm start`, then, with the same ADMIN_TOKEN: npm run test:browser
// It opens the crawl question but never starts a crawl.
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const PAGE = "http://localhost:5174/";
const SHOTS = fileURLToPath(new URL("../../docs/screenshots/", import.meta.url));
const axe = createRequire(import.meta.url).resolve("axe-core");
const TABS = { crawl: "Crawl", radar: "Freshness and conflicts", gaps: "Content gaps", feedback: "Feedback", scorecard: "Scorecard", ops: "Operations" };
let failed = 0;
const check = (name, ok, detail = "") => {
  if (!ok) failed++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${detail === "" ? "" : `: ${detail}`}`);
};

mkdirSync(SHOTS, { recursive: true });
const browser = await chromium.launch({ channel: "chrome" });
const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2, colorScheme: "light" });
const page = await context.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
await page.goto(PAGE);

const signIn = async (token) => {
  await page.getByLabel("Admin token").fill(token);
  await page.getByRole("button", { name: "Open dashboard" }).click();
};
await signIn("wrong-token-000000");
await page.getByRole("alert").waitFor();
check("a wrong token is refused", (await page.getByRole("alert").innerText()).includes("not correct"));
await signIn(process.env.ADMIN_TOKEN ?? "");

for (const [id, name] of Object.entries(TABS)) {
  await page.getByRole("link", { name, exact: true }).click();
  await page.getByRole("heading", { level: 1, name }).waitFor();
  await page.locator("[role=status]").waitFor({ state: "detached" });
  await page.locator(".stat, iframe").first().waitFor();
  if (id === "scorecard") await page.frameLocator("iframe").locator("h1").waitFor();
  await page.addScriptTag({ path: axe });
  const bad = await page.evaluate(async () =>
    (await window.axe.run({ exclude: ["iframe"] }, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] })).violations.map(
      (v) => `${v.id} (${v.nodes.length}) ${v.nodes[0].target.join(" ")}`));
  check(`${name}: no WCAG A/AA problems found`, bad.length === 0, bad.join("; "));
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  check(`${name}: fits the window`, !wide);
  await page.screenshot({ path: `${SHOTS}admin-${id}.png` });
}

await page.getByRole("link", { name: "Crawl", exact: true }).click();
await page.getByRole("button", { name: "Refresh now" }).click();
check("a crawl needs a second click", await page.getByRole("button", { name: "Start the crawl" }).isVisible());
await page.getByRole("button", { name: "Cancel" }).click();

await page.getByRole("link", { name: "Feedback", exact: true }).click();
await page.getByLabel(/Only show feedback/).uncheck();
const marks = page.getByRole("button", { name: /^Mark as reviewed/ });
const before = await marks.count();
if (before) {
  await marks.first().click();
  await page.getByRole("button", { name: /^Reopen/ }).first().waitFor();
  check("feedback can be marked as reviewed", (await marks.count()) === before - 1);
  await page.getByRole("button", { name: /^Reopen/ }).first().click();
  await page.waitForFunction((n) => document.querySelectorAll("button[aria-label^='Mark as reviewed']").length === n, before);
  check("and reopened", true);
}

await page.setViewportSize({ width: 390, height: 844 });
for (const name of Object.values(TABS)) {
  await page.getByRole("link", { name, exact: true }).click();
  await page.locator(".stat, iframe").first().waitFor();
  check(`${name}: fits a phone`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
}
check("no script errors", errors.length === 0, errors.join("; "));
await browser.close();
process.exit(failed ? 1 : 0);
