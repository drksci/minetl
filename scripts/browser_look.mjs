// `probe --compare`'s second arm: an ordinary headless Chrome opens each address once and says what came back.
// The browser identifies itself as it is (HeadlessChrome). Only the page itself is asked for, none of its parts, and
// nothing in it is answered: no CAPTCHA, no login. One JSON line an address on stdout.
//   NODE_PATH=<node_modules with playwright-core> node scripts/browser_look.mjs <timeout ms> <url>...
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright-core");

const [timeout, ...urls] = process.argv.slice(2);
const browser = await chromium.launch({ headless: true, channel: "chrome" });
const look = async (url) => {
  const page = await (await browser.newContext()).newPage();
  let seen = null; // kept from the event as well: an address that is a download never finishes `goto`
  page.on("response", (r) => { if (r.request().isNavigationRequest()) seen = r; });
  await page.route("**/*", (r) => (r.request().isNavigationRequest() ? r.continue() : r.abort()));
  let error = "";
  try {
    seen = (await page.goto(url, { timeout: Number(timeout), waitUntil: "commit" })) ?? seen;
  } catch (e) {
    error = String(e.message).split("\n")[0];
  }
  await page.close(); // what the page would do next is not asked for
  console.log(JSON.stringify({ url, status: seen?.status() ?? null, headers: seen?.headers() ?? {}, error }));
};
try {
  await Promise.all(urls.map(look));
} finally {
  await browser.close();
}
