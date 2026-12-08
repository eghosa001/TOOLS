const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { chromium } = require("playwright");
(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "flow-probe-"));
  let context;
  try {
    context = await chromium.launchPersistentContext(dir, {
      headless: true, args: ["--no-sandbox", "--disable-dev-shm-usage"]
    });
    const page = context.pages()[0] || await context.newPage();
    const started = Date.now();
    const response = await page.goto(process.env.FLOW_URL || "https://flow.google.com/", {
      waitUntil: "commit", timeout: 8000
    });
    await page.waitForLoadState("domcontentloaded", {timeout: 8000});
    const title = await page.title();
    console.log(JSON.stringify({
      browser: "chromium", ramGiB: Math.round(os.totalmem()/2**30*10)/10,
      elapsedMs: Date.now() - started, httpStatus: response?.status(), origin: new URL(page.url()).origin,
      title, authenticated: "not tested", generation: "not attempted"
    }, null, 2));
    if (!response || response.status() >= 400) process.exitCode = 1;
  } finally {
    if (context) await context.close();
    fs.rmSync(dir,{recursive:true,force:true});
  }
})().catch(e => { console.error(e.message); process.exitCode=1; });
