# SPIKE: TanStack Start on the AMA Worker

**Spike only.** Not part of the site build, CI, tests or deploy, and never deployed. The design it
informs is [docs/SPEC-APP.md](../../docs/SPEC-APP.md); its measurements are in
[measurements/README.md](measurements/README.md).

What it shows, with real data (135,963 sites from the explore file of PR #35):

- `/dossier-ama`: prerendered at build to `dossier-ama.html`, complete without JavaScript; its data
  is a JSON file written by a data step (`scripts/prepare-data.mjs` stands in for Python).
- `/dossier-ama-explore`: a client-only route (`ssr: false`, shell prerendered) that loads the explore
  file in a worker and shows a virtualised TanStack Table; region filter in a typed search param
  with today's comma-list format.
- `/dossier-ama-{slug}`: a site page rendered by the Worker on request from a card shard read through
  the assets binding; routes by the trailing id, 301 to the canonical description (D71).
- `public/_redirects`: old `/dossier-ama/` paths.
- `ask-draft/`: the drafted system prompt and tool schemas for "Ask the atlas" (no model is called).

```
npm ci
npm run data      # copies the explore file, writes summary and 1,024 card shards (git-ignored)
npm run build     # vite build: client, Worker, prerender
npm run dryrun    # wrangler deploy --dry-run (no credentials)
npm run sizes     # JS per route
node scripts/measure.mjs /path/to/checkout/site   # first row, throttled, against the current explorer
npx vite preview  # workerd: try the routes
```

Findings that matter for the build sessions: Start 1.170.1 uses `createServerFn().validator()`
(current docs say `.inputValidator()`); `@cloudflare/vite-plugin` 2.x no longer reads
`wrangler.jsonc` (pin 1.72.2); TanStack Table 9 needs `columnSizingFeature` for `getSize()`;
`prerender.autoSubfolderIndex: false` is what gives flat `dossier-ama.html` files; the prerenderer
always tries `/` unless filtered; a route's `headers()` also applies to its 404.
