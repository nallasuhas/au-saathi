// Screenshots of the admin dashboard and the widget, for the deck and README.
// Needs: the API on :8000 started with ADMIN_TOKEN in its environment, `npm run preview` in admin/ (:5174),
// and the same ADMIN_TOKEN in this process's environment. The token is never printed.
// Never clicks "Refresh now": that would send requests to au.bank.in.
//   node eval/demo/screens.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const require = createRequire(path.join(root, "admin", "package.json"));
const { chromium } = require("playwright-core");
const token = process.env.ADMIN_TOKEN;
if (!token) throw new Error("Set ADMIN_TOKEN in this process's environment");
const out = (name) => path.join(root, "docs", "screenshots", name);

const browser = await chromium.launch({ channel: "msedge" });
const admin = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
await admin.addInitScript((t) => sessionStorage.setItem("au-saathi-admin", t), token);
for (const tab of process.env.SKIP_ADMIN ? [] : ["crawl", "radar", "gaps", "feedback", "scorecard", "ops"]) {
  await admin.goto(`http://localhost:5174/#${tab}`);
  await admin.reload();
  await admin.waitForLoadState("networkidle");
  await admin.waitForTimeout(1200);
  await admin.screenshot({ path: out(`admin-${tab}.png`), fullPage: true });
  console.log("admin", tab);
}

// The widget, on its demo page, answering a real question (serve widget/ on :5500, an allowed origin).
const widgetUrl = process.env.WIDGET_URL ?? "http://localhost:5500/demo/index.html";
for (const [name, viewport] of [["widget-desktop.png", { width: 1280, height: 860 }], ["widget-mobile.png", { width: 390, height: 844 }]]) {
  const page = await browser.newPage({ viewport, deviceScaleFactor: 2 });
  await page.goto(widgetUrl);
  await page.waitForTimeout(800);
  const launcher = page.locator("au-saathi-widget").first();
  await launcher.locator("button.launcher").click();
  const input = launcher.locator("textarea[rows='1']");
  await input.fill("What is the FD rate for 3 years?");
  await input.press("Enter");
  await page.waitForTimeout(12000);
  await page.screenshot({ path: out(name) });
  console.log("widget", name);
}
await browser.close();
