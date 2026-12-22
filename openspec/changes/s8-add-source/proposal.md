# Proposal

## Why

Adding a source should need a URL and a licence. Everything else that can be found by asking the
publisher is found and written down, so a person reviews meaning and nothing else. Outline only.
Design: `docs/minetl/rebuild/PLAN.md` section 1a.

**Step S8, `add` for an unseen source.** Estimate: agent time about 2 hours.
**Implementer:** Sonnet. **Reviewer:** Opus, for what is inferred against what is asked.

## What Changes

- `minetl add <url> --licence <id>`: recognise the adapter (ArcGIS, CKAN, STAC, plain file); list
  resources with kinds and media types; find the key, the watermark and the page size the server allows;
  draft the source YAML with every inferred value written out; draft a mapping with column-to-property
  suggestions from names and types against the ontology; record a pin; print the next step.
- Reuses the read-only `minetl probe` of pull request #218 (run on 589 sources) and its health report
  instead of probing again where a result exists.
- Detects companion resources by name or type (a text file or OCR extract beside a PDF) and drafts
  `text_of` for them.
- Nothing is guessed silently: a value that could not be determined is left out and named in the output.

**Demonstration:** `add` on an Australian source from the gap list that the catalogue has not seen
produces YAML that loads, a pin that replays, and a mapping draft whose every line is marked as suggested.

## Capabilities

### New Capabilities

None in this outline.

### Modified Capabilities

None in this outline.

## Impact

- A blocked publisher is worked through the D83 ladder, never evaded; `add` reports which rung answered.
