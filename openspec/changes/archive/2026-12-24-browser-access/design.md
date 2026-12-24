# Design

## Context

See proposal.md. The current pipeline's `ScriptBrowser` starts one browser for one download. A run asks a host for many
pages or files, and some sites run a check before they serve the first.

## Goals / Non-Goals

**Goals:** a site's check runs once in a run; nothing of the session outlives the command.

**Non-Goals:** changing how the current pipeline fetches.

## Decisions

- **One long-lived browser with a session for each host** (`SessionBrowser`, `scripts/browser_session.mjs`), started
  when first needed. One browser for each request, as `ScriptBrowser` does, would run the site's check every time.
- **Downloads go through the session.** Copying its cookies into our HTTP client would be faster, but the cookies would
  leave the browser and our client would pass for it.
- **After the browser has answered for a host, that host is not asked plainly again** in the same command.
- **An HTML answer is never the file that was asked for,** even when a server mislabels JSON as HTML. A rendered page is
  not what the publisher served.
- **`probe` has no browser step behind its plain request,** or its comparison of the two clients would mean nothing.

## Risks / Trade-offs

- Node, playwright-core or Chrome is missing: the step is a refusal that says so, and the other sources go on.
- The tests of the real script are skipped on a machine without the three, so they prove the session only on the iMac.
