# Track B design: TanStack app, VIP chat, portfolios (2026-12-13)

Design session per D72 (Opus, high). Branch `claude/b-tanstack-design`, PR #46. Nothing in `site/`,
`src/`, `data/`, `deploy.yml` or `wrangler.jsonc` was changed.

## Read first

`docs/SPEC-APP.md` (short design: stack, URLs, slices, slice 1 in build detail, VIP sign-in with
the owner's dashboard steps, Ask the atlas, portfolios, amendments). `spike/tanstack/README.md` for
the API drift met.

## Done

- `docs/SPEC-APP.md`, cut to the minimum after the owner's "avoid busy work" direction (relayed by
  the lead): TanStack Start on the existing Worker, Python writes page data and React renders it;
  eight live slices plus the stretch; slice 1 specified to files and acceptance checks.
- VIP sign-in: Cloudflare Access with Google; allowlist only in the Access policy (no addresses in
  the repository); the Worker verifies `Cf-Access-Jwt-Assertion` with `jose` because `ctx.access` is
  not passed to Workers with static assets (Cloudflare docs, TanStack Start named). Cloudflare One
  is free to 50 users.
- Ask the atlas behind VIP: client tools driving the explorer, read-only server tools over published
  files, Haiku 5.5, per-person and global daily caps in a Durable Object.
- Portfolios (stretch): VIP-only page, R2 storage, pending analysis requested in interest order,
  provenance on everything, dependencies stated.
- `ROADMAP.md`: an "App slices and Stretch" entry in Track B.
- `spike/tanstack/`: built earlier in this session; builds and dry-runs as one Worker with static
  assets. Its measurements stand as taken; no further measurement per the owner's direction.

## Open (lead and owner)

1. SPEC section 10 and rule 13 amendment (SPEC-APP 9).
2. D61 amendment row for VIP sign-in and the endpoint (SPEC-APP 9).
3. Workers plan if CPU is over Free's 10 ms (unmeasured).
4. Owner's Access setup (SPEC-APP 5) before slice 5.

## Next step

Slice 1 (SPEC-APP section 4), Sonnet at high effort, after #35 merges.
