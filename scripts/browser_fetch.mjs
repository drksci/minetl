// Access ladder step 3 (SPEC-INGEST 4.3, D83): a real headless Chromium with an ordinary desktop Chrome
// User-Agent (same major version as the browser) navigates straight to a file URL and lets the site's own
// check run; the download event is saved. No CAPTCHA solving, no login, no credentials.
//   node scripts/browser_fetch.mjs <url> <out-file>
// Needs `playwright` resolvable by require (NODE_PATH) and a Chromium it can launch.
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const [url, out] = process.argv.slice(2);
if (!url || !out) { console.error("usage: browser_fetch.mjs <url> <out-file>"); process.exit(2); }

const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
const launch = { headless: true };
// A machine whose OS the bundled Chromium does not support (macOS 13) uses an installed browser instead:
// AMA_BROWSER_CHANNEL=chrome (the installed Google Chrome), or AMA_BROWSER_PATH=<executable>.
if (process.env.AMA_BROWSER_CHANNEL) launch.channel = process.env.AMA_BROWSER_CHANNEL;
if (process.env.AMA_BROWSER_PATH) launch.executablePath = process.env.AMA_BROWSER_PATH;
if (proxy) {
  const u = new URL(proxy);
  launch.proxy = { server: `${u.protocol}//${u.host}`, ...(u.username ? { username: decodeURIComponent(u.username), password: decodeURIComponent(u.password) } : {}) };
}
const browser = await chromium.launch(launch);
try {
  const major = browser.version().split(".")[0];
  const userAgent = `Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/${major}.0.0.0 Safari/537.36`;
  const context = await browser.newContext({ userAgent, acceptDownloads: true });
  const page = await context.newPage();
  const [download] = await Promise.all([
    page.waitForEvent("download", { timeout: 180000 }),
    page.goto(url, { timeout: 180000 }).catch(() => {}), // a navigation that becomes a download rejects; the event is the result
  ]);
  await download.saveAs(out);
  console.log(`saved ${out}`);
} finally {
  await browser.close();
}
