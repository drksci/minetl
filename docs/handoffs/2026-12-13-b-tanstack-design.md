# Track B design: TanStack app, progressive loading, Ask the atlas (2026-12-13)

Design session per D72 (Opus, high). Branch `claude/b-tanstack-design`. Output: a design, a
measured spike, a draft DECISIONS row. Nothing in `site/`, `src/`, `data/`, `deploy.yml` or
`wrangler.jsonc` was changed.

## Read first

`docs/SPEC-APP.md` (the design; section 0 has the decisions and the five owner calls), then
`spike/tanstack/README.md` and `spike/tanstack/measurements/README.md`.

## Done

- `docs/SPEC-APP.md`: shape (TanStack Start on the existing Worker; Python writes page data, React
  renders it), what is kept untouched, routes and caching, typed search params with today's keys,
  progressive loading (explore file split measured), Ask the atlas (endpoint contract, client
  tools, protections, cost), a nine-step migration plan plus three Ask steps, risks, versions and
  docs read.
- `spike/tanstack/`: Start 1.170.1 + Cloudflare Vite plugin 1.72.2. Prerendered landing, client-route
  explorer over the real explore file with a virtualised TanStack Table, on-request site pages from
  card shards with D71 301s, `_redirects` for old paths. Builds, dry-runs as one Worker with static
  assets (1,040 files, 250 KiB gzip upload). Measured: 96 KiB brotli of framework JS per page;
  explorer route 114 KiB; first row 0.95 to 1.5 s unthrottled, 4.7 to 4.8 s on 4G with 4x CPU, not
  slower than the current explorer under the same server (whose first row is 1.4 to 2.0 s and 5.7 to
  6.2 s).
- `spike/tanstack/ask-draft/`: system prompt and six tool schemas; cost about US$0.001 a question on
  Haiku 5.5 (character estimate; `count_tokens` not run).
- Draft DECISIONS row (D61 amendment) and SPEC section 10 / rule 13 amendment text: SPEC-APP 6.9.
  DECISIONS.md itself is not edited; the owner numbers and adopts it.

## Decisions taken here, and why

- Start over libraries-only: one card component for the site page and the drawer (SPEC-UX section
  6), one router for D71's resolution order; the cost (96 KiB, a Node toolchain) is measured.
- Cloudflare Vite plugin 1.x, not 2.x: 2.x ignores `wrangler.jsonc` and depends on the beta `cf` CLI.
- Table only gets the virtual window: over all 135,963 rows its row model costs 23 to 60 ms per
  update, which would eat the 100 ms facet budget.
- Explore file split into core, names and ids (not Range requests, not by region): measured 1.1 MB
  of 3.0 MB carries the map and every count.
- Ask the atlas uses client tools only, Haiku 5.5 with no escalation, a Durable Object daily cap,
  Turnstile per question; off by default until an evaluation with the owner's key.

## Open (for the lead and owner)

1. SPEC section 10 and rule 13 forbid npm, a framework and a server: amendment needed (SPEC-APP 6.9).
2. Workers plan: React SSR and stream relaying may exceed Free's 10 ms CPU; step 2 measures it.
3. D61 amendment, model and daily cap for Ask (SPEC-APP 6.9; US$1 a day proposed).
4. Plugin 1.x pin (above).
5. Page data generated at build, not committed (card shards are 32 MB).
6. `ask` joins the reserved slug words (SPEC-PERMALINKS 1a), when the design is approved.
7. ROADMAP R4 row: replaced by SPEC-APP step 1 if approved.

## Known limits of the evidence

Not deployed: `_redirects`, `_headers`, Workers Caching and Worker CPU were seen only in workerd
locally or not at all. Timings come from the agent sandbox, not a phone. The comparison with the
current explorer is not like for like (it also starts the map). No model was called.

## Next step

If approved: SPEC-APP section 7, step 1 (app shell, flat URLs, landing, the R2 explorer served
unchanged), Sonnet at high effort, starting from `spike/tanstack/` and this handoff.
