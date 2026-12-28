# Proposal

**Approved by the architect, 2026-12-28,** under the owner's delegation of 2026-12-24. Milestone M14. Implemented by Opus,
reviewed by an Opus agent that did not write it.

**The owner asked, 2026-12-28:** "gh repo is now public please use a skill to produce beautiful high quality project / arch /
functionality / etc etc -- full docs, including diagrams concepts, flows, etc etc -- create and use a skill for this if
required and configure to a professional / enterprise best practice level as autoamted as possible"; "if it helps to manage
specs and roadmap use that gh projects oto up to you though"; and "if you can make it a better / even more polished level to
this https://github.com/drksci/pelickan (Reamme and docs via pages)"; "use svg / mermaid / whatever, that adapts with page style / light dark not raster images for
daigrams figures etc etc (anything other than screenshots)"; "all docs should be under https://drksci.github.io/minetl/ other
than the readme.md for git"; "diagrams super ugly isn't there beautiful mermaid or ascii or ai diagarms we can use sleek shadcn
style minimal modern elegant".

## Why

The guide covers the source layer. It has no page on the architecture, the words, how to use the data or what comes next, no
search, and nobody can look one source up among hundreds. Its checks run only when somebody runs them.

## What Changes

- `docs/guide`: pages for the architecture, the concepts, using the data and the roadmap. It stays the only copy.
- `site/`: a website with a page for every document of `docs/` and each requirement in force, with search over all of it and a
  list of sources that can be narrowed. Astro Starlight, which the owner's reference uses, so nothing bespoke renders it.
- `.github/workflows/docs.yml`: each pull request checks that the guide says what the code says, that every link leads
  somewhere, and that every page draws in a real browser. A merge to `main` publishes to GitHub Pages.
- `.agents/skills/minetl-docs`: how a page is written, drawn and checked, for the agents that will do it.
- The front page, issue forms, a pull request template, and a monthly update of the site's packages.

**GitHub Projects is not used.** The specs, tasks and state are in OpenSpec, which `AGENTS.md` makes the one place for them. A
board would be a second copy to keep in step. The roadmap page reads each open change's progress from OpenSpec instead.

## Success

- `npm run build` fails on a link that leads nowhere; `npm run look` opens every page in two sizes and themes and reports 0 wrong.
- `pytest tests/minetl/rebuild/test_guide.py` passes.
- https://drksci.github.io/minetl/ answers, published by the workflow.

## Impact

- `README.md`, `CONTRIBUTING.md`, `AGENTS.md`, `docs/README.md`, `docs/guide/**`, `docs/minetl/rebuild/OPERATING.md`
- `site/**`, `.github/**`, `.agents/skills/minetl-docs`, `.claude/skills/minetl-docs`
- No Python dependency, no behaviour of a run and nothing published on Hugging Face changes. GitHub Actions and Pages are free
  for a public repository.
