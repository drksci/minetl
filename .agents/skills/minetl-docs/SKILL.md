---
name: minetl-docs
description: How to write, draw, check and publish minetl's documentation (docs/guide, the README and the website at drksci.github.io/minetl). Use when a page of the guide, a Mermaid diagram, the README, the docs site or its workflow is added or changed, when a change to the code alters how a part works, or when asked to improve, review or publish the docs.
---

# minetl's documentation

All documents are read at https://drksci.github.io/minetl/; only the README is meant for GitHub. `docs/guide/` holds their source
and is the only copy: `site/` makes the pages whenever one changes on `main`, and shows nothing else of `docs/`. In the README, link to the website.

## Where a fact goes

| The fact | Goes in | Never in |
|---|---|---|
| how a part works, for a reader | its page in `docs/guide` | the README, beyond one line and a link |
| a connector's options, a source, a setting, a limit, a command | the docstring, description, constant or help text that holds it, or the words in `runner/guide.py`; then run the generator | the generated part of a page |
| what the software must do | a spec, through an OpenSpec change | the guide |
| why it is built this way | a sentence in the guide; the decision itself in an ADR in `docs/minetl/rebuild/adr` | a link from the guide |
| what is planned | a page marked `draft` in `pages.mjs`, or a section that opens with `> **Draft.**`, where it will stay | a plan or a design file the guide links to |
| what is next | `docs/guide/roadmap.md`, for a reader outside | a board or an issue list |
| how the work is run | `docs/minetl/rebuild/OPERATING.md` | the guide |

Read the code before writing about it. A page says what is true on `main` today; what is only planned is marked as a draft. The
reader is from outside: no decision numbers, names of sprints or people, machines, or history. Examples use data that anyone who works
with maps, data or AI knows; a made-up one says so. Use the field's own term where it is exact, explained once and listed in the glossary.

## A page

Pages, menu groups and headings are single plain words, with no hyphen or compound: `Fetching`, not `How a source is fetched` (owner,
2026-12-28). A page opens with the whole idea in one simple picture; detail comes further down or on a page of its own. A page about
something that can be run has a `CLI` section with the commands.

1. A title, then one or two sentences that answer the page's question. They become its description in search.
2. A drawing within the first screen.
3. Sections that each answer one question, the common one first. Tables for things that are compared or looked up.
4. Links to the code, spec or ADR behind it, relative to the file (`../../src/…`). The site turns them into pages or GitHub links.

Write plain, short sentences in the present tense. One word for one thing: the words are in `docs/guide/glossary.md`. No
sales words. Numbers come from a generated part or are left out, because a number typed by hand goes stale. Never say or
imply that a mine is open, safe or accessible.

A new page of the guide also needs a line in `site/scripts/pages.mjs` (its place in the menu) and a row in
`docs/guide/README.md`. The build fails when the menu lacks a page.

What has a shape (a mapping, a match, a choice, a flow) leads with a figure of our own: `<!-- figure: name -->`, defined in
`site/scripts/figures.mjs`. In all of them blue is a publisher's word, yellow the shared vocabulary and violet an AI model.

A block marked `yaml` in the guide is a catalogue entry or run settings, and the tests load it as one. Mark any other YAML
`yml`, such as a mapping or a rule that is only proposed.

## A drawing

Mermaid text, so that it is reviewed with the page. `site/scripts/draw.mjs` draws it as SVG with `beautiful-mermaid` when the site
is built, in the page's own colours, light or dark. What that cannot draw is an SVG with a light and a dark form. A raster image (PNG, JPEG, WebP) is for a screenshot
and nothing else (owner, 2026-12-28); its alt text begins with "Screenshot". `npm run look` fails on any other.

| To show | Use |
|---|---|
| parts, and what flows between them | `flowchart` |
| who asks whom, in order | `sequenceDiagram` |
| the life of one thing | `stateDiagram-v2` |
| tables, their columns and keys | `erDiagram`, the one side first: `A \|\|--o{ B` |

- One idea in each, and at most about 12 boxes. Two small drawings are better than one large one.
- It has to be readable at 390 pixels as well as on a desk: `LR` for up to five steps, `TB` for more.
- Name the part in `<b>bold</b>`, then say what it does in at most two short lines, broken with `<br/>`.
- No colours in the text: the site gives both themes theirs (`site/src/styles/site.css`). Say a state in words, such as *being redesigned*.
- A label on an arrow says what goes along it: one to four words.
- Define a box before an arrow in another group names it, or only its id is drawn. The build fails when a label or an arrow of the
  text is not in the drawing, and says which.

## Checks

On the iMac (nothing is installed on the laptop), from the repository's root:

```sh
python -m minetl.runner.guide                     # writes the generated parts
pytest -q tests/minetl/rebuild/test_guide.py      # generated parts, states, links on GitHub
cd site && npm ci && npm run build                # the pages and every link between them
npm run look -- --shots                           # opens every page in Chrome; pictures in site/shots
```

`look` opens each page light and wide, then dark and narrow, and fails on a drawing shown as text or cut off, a page wider than the
screen, or a script error. **Look at the pictures of each page you changed.** A drawing can be valid and still unreadable.

The same checks run on the pull request (`.github/workflows/docs.yml`), which keeps the pictures as the artifact `pages`:
`gh run download <run> -n pages`. Use that when the iMac is busy. A merge to `main` publishes the site.

## Before it is done

- [ ] Each claim was checked against the code, a command's output or a spec, not memory or another page.
- [ ] Commands and queries on the page were run as they are written.
- [ ] The pictures were looked at, in both themes.
- [ ] The README still says the same as the guide.
