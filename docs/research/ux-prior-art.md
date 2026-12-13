# UX prior art (read 2026-12-13)

Read by an exploration agent in the local clones of Quinten (`drksci-labs-quinten`,
`quinten`), `latlng`, and the current `site/`; Stope was summarised by the owner's parent
session (its repository is not attached here).

## Worth reusing

1. Facets defined as data, with collapsible sections, count badges and "+N more"
   (Quinten `apps/web/app/console/map/page.tsx`).
2. Removable active-filter chips and "Clear all" (same file).
3. Commodity tiles grouped by category that cycle include, exclude, off
   (Quinten `components/map/right-panel.tsx`).
4. A detail drawer floating over the map instead of leaving it.
5. Nearby sites with distances on the detail view (Quinten dossier).
6. One jump box for area, reference or coordinates (latlng `scene-shell.tsx`).
7. A live count pill; slim progress and zoom hints as loading and empty states.
8. Labels that shorten on phones, a full-map toggle, a bottom sheet.
9. Open in Google or Apple Maps; KML export.
10. From Stope: state picker with counts, "Digging up…" console, "Site Induction".

## Not to copy

A hard dependency on a Mapbox token with no fallback; a server bounding-box API that
loads nothing below zoom 5; Next.js and the heavy graph libraries; rounded, shadowed,
glass styling; hard-coded commodity colour tables that disagree with the ontology (RE
is rhenium in the vocabulary but "rare earths" in two UI files); filter state kept out
of the URL; forced dark mode; geolocation and reverse-geocode prompts on load.

## Commodity groups in the ontology

precious 8, base 19, battery 4, rare earth 17, industrial 24, energy 6, other 20 (98).

## Gold columns the explorer does not use

`primary_commodity_code`, `has_production`, `member_count`, `alt_names` in the list;
`working_type`, `discovery_year`, `coord_accuracy_m` are shown but not filterable.
Not yet in gold: `site_kind`, `size_class`, era, deposit type, commodity group.
