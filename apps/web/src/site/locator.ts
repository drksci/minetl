// A small inline locator for a site page: a coarse outline of Australia and a dot at the site. No map service, no request
// per view (D79): a fixed outline of about seventy points, drawn as SVG in the page. The outline is schematic (good to a
// few tens of kilometres), so the figure locates a site in the country, never on the ground; the caption says so.

// [lon, lat] in degrees, clockwise from Cape York. Mainland, then Tasmania.
const MAINLAND: [number, number][] = [
  [142.5, -10.7], [143.5, -14.0], [145.3, -15.0], [145.8, -16.9], [146.3, -19.0], [148.7, -20.3], [150.5, -22.5],
  [151.3, -23.9], [153.0, -25.8], [153.6, -28.2], [153.1, -30.3], [152.5, -32.5], [151.2, -33.9], [150.2, -35.7],
  [149.9, -37.5], [147.9, -37.9], [146.3, -39.1], [144.9, -37.9], [143.5, -38.8], [141.0, -38.4], [140.0, -37.5],
  [139.6, -36.5], [138.1, -35.6], [138.5, -34.9], [137.8, -32.5], [136.0, -34.8], [135.1, -34.6], [134.1, -32.7],
  [131.0, -31.5], [126.0, -32.3], [123.6, -33.9], [119.9, -33.9], [117.9, -35.1], [115.0, -34.3], [115.7, -32.0],
  [114.9, -29.0], [113.2, -26.1], [113.6, -24.5], [114.1, -21.8], [116.8, -20.6], [118.6, -20.3], [121.0, -19.5],
  [122.2, -18.0], [123.6, -16.4], [125.0, -14.6], [126.9, -13.8], [128.2, -14.9], [129.6, -14.9], [130.0, -13.0],
  [130.8, -12.4], [132.6, -11.5], [134.6, -12.0], [136.0, -12.2], [136.8, -12.3], [135.9, -13.3], [135.5, -14.8],
  [137.0, -16.0], [139.3, -17.4], [140.8, -17.5], [141.6, -15.0], [141.6, -12.6],
]
const TASMANIA: [number, number][] = [
  [144.7, -40.7], [148.3, -40.9], [148.3, -42.2], [147.3, -43.3], [146.0, -43.6], [145.2, -42.2], [144.6, -41.0],
]

const WEST = 112
const NORTH = -9
const EAST = 155
const SOUTH = -44.5
const K = 10 // units per degree of latitude
const COS = Math.cos((27 * Math.PI) / 180) // longitude scale at the middle latitude

const x = (lon: number) => Math.round((lon - WEST) * K * COS * 10) / 10
const y = (lat: number) => Math.round((NORTH - lat) * K * 10) / 10
const path = (pts: [number, number][]) => `M${pts.map(([lo, la]) => `${x(lo)} ${y(la)}`).join('L')}Z`

const WIDTH = x(EAST)
const HEIGHT = y(SOUTH)
const OUTLINE = `<path class="land" d="${path(MAINLAND)}${path(TASMANIA)}"/>`

/** The locator SVG for a position, or '' when it is outside the outline's frame (a site offshore or abroad). */
export function locatorSvg(lat: number, lon: number, label: string): string {
  if (!(lon >= WEST && lon <= EAST && lat <= NORTH && lat >= SOUTH)) return ''
  const cx = x(lon)
  const cy = y(lat)
  return `<svg class="locator-map" viewBox="0 0 ${WIDTH} ${HEIGHT}" role="img" aria-label="${label}">${OUTLINE}`
    + `<circle class="halo" cx="${cx}" cy="${cy}" r="22"/><circle class="ring" cx="${cx}" cy="${cy}" r="11"/><circle class="dot" cx="${cx}" cy="${cy}" r="5"/></svg>`
}

/** Links that open the site's position in public map viewers: satellite and aerial imagery, topography with hillshade,
 * and 3D. Each is a plain link; the page makes no request to any of them. */
export function deepLinks(lat: number, lon: number): { label: string; href: string }[] {
  const la = lat.toFixed(6)
  const lo = lon.toFixed(6)
  return [
    { label: 'Satellite (Google Maps)', href: `https://www.google.com/maps/@?api=1&map_action=map&center=${la},${lo}&zoom=17&basemap=satellite` },
    { label: '3D (Google Earth)', href: `https://earth.google.com/web/@${la},${lo},0a,1500d,35y,0h,0t,0r` },
    { label: 'Aerial (Bing Maps)', href: `https://www.bing.com/maps?cp=${la}~${lo}&lvl=17&style=a` },
    { label: 'Satellite (Apple Maps)', href: `https://maps.apple.com/?ll=${la},${lo}&t=k&z=17` },
    { label: 'Topography and hillshade (OpenTopoMap)', href: `https://opentopomap.org/#map=15/${la}/${lo}` },
    { label: 'OpenStreetMap', href: `https://www.openstreetmap.org/?mlat=${la}&mlon=${lo}#map=16/${la}/${lo}` },
  ]
}
