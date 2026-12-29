# Proposal: guide-sections

**Status: approved by the architect on 2026-12-29.** The owner asked for sections that are always open, each with an overview page of its own, and for
examples shown in a code preview with GraphQL and Python side by side where the API answers the question.

## Why

A reader who compared the guide with CocoIndex's found it behind on structure, reference and first steps. Sections folded away their pages and had
no page themselves, no page listed the columns of the published table, and nothing led a newcomer from no knowledge to a first result.

## What Changes

1. **Menu:** every section stays open, and its name is a link to its overview. The build fails when an overview leaves out a page of its section.
2. **First steps:** a quickstart that ends with the reader's own query.
3. **Reference:** a page of the columns of the table of sites, and a page of every source by country. Both are written from the code and the catalogue.
4. **Examples:** the program is shown a piece at a time with its explanation, in a tab for Python. Three have a second tab with the GraphQL of the
   API that `serve-layer` designs, marked as a draft. The others ask what that API does not offer.

The guide's components are Starlight's own (tabs, code frames, badges). Two of them, the menu and the page title, are replaced through Starlight's
setting for that. This builds no part of `serve-layer`.

## Capabilities

### Modified Capabilities

- `documentation`: sections and their overviews; the columns and the coverage; examples in more than one language.

## Superseded

On 2026-12-29 the owner asked for a guide built around a made-up sample (D190). The change `guide-sample` replaces the ten programs on published data, the real
mines and the pages of columns and coverage. What this change says of them no longer holds, and its delta no longer has it.
