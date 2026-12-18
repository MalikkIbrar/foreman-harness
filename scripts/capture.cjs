// Records README screenshots + frames for the demo GIF while driving the live dashboard (app must be running on BASE).
//   NODE_PATH=<dir containing @playwright/test> FRAMES_DIR=/tmp/frames node scripts/capture.cjs
const { chromium } = require("@playwright/test");
const path = require("path"), fs = require("fs");
const BASE = process.env.BASE || "http://127.0.0.1:8300", OUT = path.join(__dirname, "..", "docs"), FRAMES = process.env.FRAMES_DIR;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 }, recordVideo: { dir: path.join(OUT, "video"), size: { width: 1280, height: 800 } } });
  const page = await ctx.newPage();
  let grabbing = !!FRAMES, n = 0;
  if (FRAMES) { fs.mkdirSync(FRAMES, { recursive: true }); (async () => { while (grabbing) { await page.screenshot({ path: path.join(FRAMES, `f${String(n++).padStart(4, "0")}.png`) }).catch(() => {}); await sleep(450); } })(); }
  const shot = (name, full = false) => page.screenshot({ path: path.join(OUT, "img", name), fullPage: full });
  await page.goto(BASE);
  await page.getByTestId("conn").filter({ hasText: "live" }).waitFor();
  await page.getByTestId("agent-scout-1").waitFor();
  await sleep(2500); await shot("01-idle.png");

  await page.getByTestId("assign").click();
  await sleep(5000); await shot("02-agents-working.png");
  await page.locator("#shot:not([hidden])").waitFor({ timeout: 60000 });
  await sleep(1500); await shot("03-live-browser.png");

  await page.getByTestId("kill").click();                        // chaos: kill -9 a busy agent
  await page.locator('[data-testid^="state-"]', { hasText: "stopped" }).first().waitFor({ timeout: 15000 });
  await shot("04-agent-killed.png");
  await page.locator("#mgr-state", { hasText: "goal complete" }).waitFor({ timeout: 150000 });
  await sleep(2500);
  await shot("05-goal-complete.png");
  await page.locator("#report").scrollIntoViewIfNeeded(); await sleep(1000);
  await shot("06-report-and-skills.png");
  grabbing = false; await sleep(600);
  await ctx.close(); await browser.close();
})();
