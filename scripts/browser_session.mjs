// Access ladder step 3 for the rebuild (D83): one headless Chrome for a whole run, one in-memory context for each host,
// so a site's own check runs once and its cookies serve the later requests to that host from the same session. The
// browser identifies itself as it is (HeadlessChrome). No CAPTCHA, no login, no credentials, no profile on disk;
// no cookie is read, printed or written. It ends when stdin closes.
//   NODE_PATH=<node_modules with playwright-core> node scripts/browser_session.mjs
// stdin, one JSON line a request: {id, url, out, max_bytes, timeout_ms, settle_ms}
// stdout: {ready} once, then one line a request: {id, kind, status, content_type, challenge, error}
//   kind: file (the body as served is in `out`), page (only a web page or an error was shown), too_large, silent, error
import { createRequire } from "node:module";
import { open } from "node:fs/promises";
import { createInterface } from "node:readline";

const say = (message) => process.stdout.write(`${JSON.stringify(message)}\n`);
const brief = (error) => String(error.message ?? error).split("\n")[0].slice(0, 200);

let browser;
try {
  const { chromium } = createRequire(import.meta.url)("playwright-core");
  browser = await chromium.launch({ headless: true, channel: "chrome" });
} catch (error) {
  say({ ready: false, error: brief(error) });
  process.exit(1);
}
say({ ready: true });

const contexts = new Map(); // host -> its context; kept in memory only
const contextOf = (host) => {
  if (!contexts.has(host)) contexts.set(host, browser.newContext());
  return contexts.get(host);
};

// The main document's response is held at the protocol, before Chrome shows or downloads it, so a displayed JSON body and
// a download are read the same way, as served, and never as a rendered page. A web page (HTML, or a marked challenge)
// is let through to run; what it loads next is looked at in turn.
async function get({ url, out, max_bytes, timeout_ms, settle_ms }) {
  const context = await contextOf(new URL(url).host);
  const page = await context.newPage();
  let stall, settle;
  try {
    const cdp = await context.newCDPSession(page);
    const main = (await cdp.send("Page.getFrameTree")).frameTree.frame.id;
    let seen = { status: null, content_type: "", challenge: false };
    let done;
    const answer = new Promise((resolve) => {
      done = (kind, more) => resolve({ kind, ...seen, ...more });
    });
    const stalled = () => {
      clearTimeout(stall);
      stall = setTimeout(() => done(seen.status === null ? "silent" : "page"), timeout_ms);
    };

    const save = async (requestId, length) => {
      const { stream } = await cdp.send("Fetch.takeResponseBodyAsStream", { requestId });
      const file = await open(out, "w");
      let size = 0;
      try {
        for (let eof = false; !eof && size <= max_bytes; ) {
          stalled();
          const part = await cdp.send("IO.read", { handle: stream, size: 1 << 20 });
          const bytes = Buffer.from(part.data, part.base64Encoded ? "base64" : "utf8");
          size += bytes.length;
          if (size <= max_bytes) await file.writeFile(bytes);
          eof = part.eof;
        }
      } finally {
        await file.close();
      }
      if (size > max_bytes) return done("too_large");
      if (size < length) return done("error", { error: "the body was cut short" });
      done("file");
    };

    cdp.on("Fetch.requestPaused", async (event) => {
      const { requestId, frameId, responseStatusCode: status } = event;
      try {
        if (frameId !== main || status === undefined || (status >= 300 && status < 400)) {
          await cdp.send("Fetch.continueRequest", { requestId });
          return;
        }
        const headers = Object.fromEntries((event.responseHeaders ?? []).map((h) => [h.name.toLowerCase(), h.value]));
        const challenge = "x-amzn-waf-action" in headers || headers["cf-mitigated"] === "challenge";
        seen = { status, content_type: headers["content-type"] ?? "", challenge };
        clearTimeout(settle);
        if (challenge || /html/i.test(seen.content_type)) {
          await cdp.send("Fetch.continueRequest", { requestId });
          // the site's check may replace this page with what was asked for
          if (status === 404 || status === 410) done("page");
          else settle = setTimeout(() => done("page"), settle_ms);
          return;
        }
        if (status >= 400) done("page");
        else await save(requestId, headers["content-encoding"] ? 0 : Number(headers["content-length"] ?? 0));
        await cdp.send("Fetch.failRequest", { requestId, errorReason: "Aborted" }); // nothing is left to show
      } catch (error) {
        done("error", { error: brief(error) }); // after an answer this changes nothing
      }
    });
    await cdp.send("Fetch.enable", { patterns: [{ urlPattern: "*", resourceType: "Document", requestStage: "Response" }] });
    stalled();
    page.goto(url, { timeout: timeout_ms, waitUntil: "commit" }).catch((error) => {
      if (seen.status === null) done("error", { error: brief(error) });
    });
    return await answer;
  } finally {
    clearTimeout(stall);
    clearTimeout(settle);
    await page.close().catch(() => {});
  }
}

const lines = createInterface({ input: process.stdin });
lines.on("line", async (line) => {
  const request = JSON.parse(line);
  try {
    say({ id: request.id, ...(await get(request)) });
  } catch (error) {
    say({ id: request.id, kind: "error", error: brief(error) });
  }
});
lines.on("close", async () => {
  await browser.close().catch(() => {});
  process.exit(0);
});
