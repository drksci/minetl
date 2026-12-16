// The fine-stroke symbol set (ROADMAP R2.4): one small line drawing per kind of working, drawn like the
// site's plates (a pen stroke, round ends, no fills) on a 16-unit grid. The map draws them on the second
// line of a site's label; anything else that shows a kind of working (a legend, a drawer) takes the same
// drawings from here, as SVG.
//
// Each drawing is SVG path data. The map paints it with Path2D, so no image is loaded: the symbols are
// drawn on the spot in the theme's ink (tokens.css), at the screen's pixel ratio.
export const SYMBOLS = {
  // a headframe over the collar: two legs, a sheave at the top, the shaft below the ground line
  shaft: { label: "Shaft", d: "M1.5 12.5H14.5M4 12.5L7.3 4.2M12 12.5L8.7 4.2M9.4 2.9A1.4 1.4 0 1 1 6.6 2.9A1.4 1.4 0 1 1 9.4 2.9M8 4.3V15.5M5.6 9H10.4" },
  // a sloping drive from the surface: the ground line broken by the portal, two parallel walls going down to the face
  decline: { label: "Decline", d: "M1 4.5H3M7 4.5H15M3 4.5L12 13.5M7 4.5L14.5 12M12 13.5L14.5 12" },
  // a portal in a hillside: the slope, and an arched opening into it
  adit: { label: "Adit", d: "M1 14.5H15M3.5 14.5V9.5A4.5 4.5 0 0 1 12.5 9.5V14.5M6 14.5V10A2 2 0 0 1 10 10V14.5" },
  // an open cut in section: benches stepping down to the floor
  opencut: { label: "Open cut", d: "M0.5 5H3L4.5 8H6L7 11H9L10 8H11.5L13 5H15.5" },
  // a trench or costean in plan: a long narrow cut with its spoil along one side
  trench: { label: "Trench", d: "M1.5 6.5H14.5V9.5H1.5ZM2.5 12H4.5M6.5 12H8.5M10.5 12H12.5" },
  // alluvial workings: water over gravel
  alluvial: { label: "Alluvial", d: "M1 6Q3 4 5 6T9 6T13 6T15 5.5M3 10.5H3.01M7 10.5H7.01M11 10.5H11.01M5 13H5.01M9 13H9.01M13 13H13.01" },
  // tailings: a flat-topped dam with its layers
  tailings: { label: "Tailings", d: "M1 13.5L4.5 6.5H11.5L15 13.5ZM3 9.5H13M2 11.5H14" },
  // a mullock dump: a cone of spoil on the ground line
  dump: { label: "Dump", d: "M0.5 13.5H15.5M2 13.5L8 4L14 13.5M6 10.5H6.01M9.5 11H9.51M8 8H8.01" },
  // a stamp battery: the frame, three stems and the mortar box
  battery: { label: "Battery", d: "M2 15V3H14V15M2 3V1.5M14 3V1.5M5 3V10M8 3V10M11 3V10M3.5 10H12.5V13H3.5Z" },
};
export const GRID = 16;
export const STROKE = 1.15;   // in grid units: close to the site's hairline at the size the map draws them

// A symbol as SVG markup, `size` px square, stroked in currentColor.
export const symbolSvg = (kind, size = 16) => (SYMBOLS[kind]
  ? `<svg viewBox="0 0 ${GRID} ${GRID}" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="${STROKE}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${SYMBOLS[kind].d}"/></svg>`
  : "");

// A symbol as raw RGBA pixels for a map's addImage: `size` CSS px square at `ratio` device px per CSS px,
// stroked in `colour`. With `sdf`, the alpha of the stroke only (white), for a map image the map recolours.
export function symbolImage(kind, { colour = "#000", size = 14, ratio = 2, sdf = false } = {}) {
  const px = Math.max(1, Math.round(size * ratio));
  const c = document.createElement("canvas");
  c.width = c.height = px;
  const g = c.getContext("2d");
  if (!g || !SYMBOLS[kind]) return null;
  g.scale(px / GRID, px / GRID);
  g.lineWidth = STROKE;
  g.lineCap = "round"; g.lineJoin = "round";
  g.strokeStyle = sdf ? "#fff" : colour;
  g.stroke(new Path2D(SYMBOLS[kind].d));
  return { width: px, height: px, data: new Uint8Array(g.getImageData(0, 0, px, px).data.buffer) };
}
