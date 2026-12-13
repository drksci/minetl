# Mapbox: what the terms allow (read 2026-12-13)

Read for DECISIONS D39. Sources opened on 2026-12-13: Mapbox Product Terms ("Last Updated:
October 20, 2026", PDF linked from mapbox.com/legal/product-terms; cited as PT), Terms of
Service (mapbox.com/legal/tos, "Last updated March 31, 2024"), mapbox.com/pricing, the
attribution and tokens guides, the Interlaken API reference, guides and blog post, the
Terrain-DEM, Terrain-RGB and Satellite tileset references, and the GL JS `LICENSE.txt`.
Clauses 1.6, 1.7.2, 1.7.3, 1.9, 1.10 and 1.12 were re-checked by the lead in the PDF
text; the rest is as reported by the research agent. Not opened: the Master Services
Agreement and the Interlaken versions-and-branches guide.

## Findings

| Question | Answer | Clause |
|---|---|---|
| Analyse or derive data from Mapbox imagery or terrain (slope, hydrology, feature detection, stored results) | **No.** | PT 1.6: "Customer shall not trace or otherwise derive or extract content, data and/or information from the Service Offerings except that Customer may use Studio or third-party software to trace Mapbox Maps solely comprised of satellite imagery to produce derivative vector datasets (i) for non-commercial purposes or (ii) for OpenStreetMap." PT 1.9: "(ii) not perform bulk or automated queries, (iii) not scrape or systematically download Licensed Map Content ... (v) not export, download, cache or store Licensed Map Content or other results from the Service Offerings." |
| Machine learning on Mapbox content | **No.** | PT 1.5: "(ii) use the Service Offerings to train, operate or improve machine-learning or artificial intelligence (AI) technologies" |
| The Terrain-DEM page says "both visual and analytical" | Documentation, not a licence grant. It covers in-map use (styling slope, hillshade, 3D). PT 1.6 and 1.9 have no terrain exception | Terrain-DEM reference |
| Print and PDF (maps, guidebooks) | **Not without a purchased right.** Free rights: incidental promotional use, and 100 Studio exports per account lifetime, Streets style only (not satellite) | PT 1.7, 1.7.2, 1.7.3: "All print rights are limited to: Mapbox Streets v8 or later" |
| Offline packs for other apps (MBTiles, GeoPDF, Avenza, OsmAnd) | **No.** Cache only on the requesting device, 30 days | PT 2.8.1, 1.9(v), 1.10 |
| Interlaken on a public site today | **No.** It is a beta ("public beta" in the docs, "public preview" in the blog) and beta offerings are for internal evaluation only | PT 1.12: "Customer agrees to only access and use them for internal evaluation for the sole purpose of deciding whether to use the Beta Service Offerings if released for production use. Mapbox may change, discontinue or suspend Customer's use of any Beta Service Offering at any time with or without notice." |
| Mapbox GL JS with our own data | Allowed. Proprietary from v2, needs an account; a map load is billed on initialisation whatever the tile source; the Mapbox logo must show | GL JS LICENSE.txt; PT 2.14, 3.44; attribution guide |
| Uploaded data | We keep ownership; Mapbox takes a hosting licence. "Customer is solely responsible for creating back-ups prior to upload" | ToS "Your Content"; PT 1.18, 3.23 |
| Mixing with open data | Must not cause Mapbox content to fall under an open or share-alike licence. Our data stays ours; never store Mapbox content in a published layer | PT 1.13 |
| LiDAR | No Mapbox LiDAR product found. Terrain-DEM states no metre resolution or Australian source, only "available up to zoom 14" | Terrain-DEM reference |

## Costs and limits

- Map loads: first 50,000 a month free, then $5.00 per 1,000 (mapbox.com/pricing).
- Tiling (MTS): 10,000 MB and 20 compute units a month free; then $0.007 per MB and
  $0.90 per unit. Hosting: 750 tileset-days a month free. The MTS guide says jobs under
  200 MB at zoom 11 or more use fewer than 5 units. Not measured for our data; Interlaken
  can quote a publish before billing.
- Interlaken (beta): storage, upload and query free; general-availability pricing not
  published. Input GeoJSON, line-delimited GeoJSON, TopoJSON, FlatGeobuf, KML, GPX, in
  WGS84; 300 MB per file in the API reference (the blog says 1 GB); 100 queries a minute;
  1,000 features per response; no export.
- Tokens: a public token can be URL-restricted (not the default public token). Paths and
  subpaths are supported; **wildcards are not**, so `drksci.com/dossier-*` cannot be
  entered. Subdomains of an allowed URL are allowed. Restrictions are "a best-effort
  mitigation technique". Secret scopes `tilesets:list|read|write` are in the tokens guide;
  `datasources:read|write|list` appear only in the Interlaken API reference.

## Contradictions seen

- Upload limit: 300 MB (API reference) against 1 GB (blog).
- The ToS list of "Your Content" does not name Interlaken or the Data Workbench; PT 3.23 does.
