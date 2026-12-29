// The map of the flood example. Its shapes and numbers are worked out by the example's own program (`flood_map.py`), and `flood.js` moves
// the rain. Without a script it shows the rain of Halloween.

/** The rain that the gauge measured, as a step of the slider. */
const HALLOWEEN = 8;
const GHOST = 'M-8 9V-2a8 8 0 0 1 16 0V9l-3-2.600-2.500 2.600L0 6.400-2.500 9-5 6.400z';
let drawn = 0;

/** The map, the rain, and what the program says of each house. */
export function flood({ numbers, drawing }) {
	const id = `flood${drawn++}`;
	const { size: [w, h], spots } = drawing;
	const layer = (kind, paths) => paths.map((d) => `<path class="${kind}" d="${d}"/>`).join('');
	const house = ({ name, free, near }, i) => {
		const [x, y] = spots[i];
		const left = x > w * 0.6;
		return `<g class="house${free[HALLOWEEN] ? '' : ' cut'}" data-house="${i}" transform="translate(${x} ${y})"><circle class="reach" r="22"/><path class="ghost" d="${GHOST}"/><circle class="eye" cx="-2.800" cy="-2" r="1.300"/><circle class="eye" cx="2.800" cy="-2" r="1.300"/><text x="${left ? -14 : 14}" y="4" text-anchor="${left ? 'end' : 'start'}">${name}</text></g>`;
	};
	const map = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="A map of Acme County: hills, Cold Creek with the water of the storm, a ford and three haunted houses"><defs><clipPath id="${id}"><rect width="${w}" height="${h}" rx="14"/></clipPath></defs><g clip-path="url(#${id})"><rect class="ground" width="${w}" height="${h}"/>${layer('shade', drawing.shade)}${layer('line', drawing.lines)}<g class="soil">${layer('', drawing.soil)}</g>${drawing.land.map((d, i) => `<path class="land${i === 2 ? ' on' : ''}" data-land="${i}" d="${d}"/>`).join('')}${drawing.rills
		.map(([wide, d]) => `<path class="rill" style="--w:${wide}" d="${d}"/>`).join('')}${drawing.wet.map((d, i) => (d ? `<path class="wet${i <= HALLOWEEN ? ' on' : ''}" data-wet="${i}" d="${d}"/>` : '')).join('')}<path class="creek" d="${drawing.creek}"/>${drawing.arrows.map(([x, y, turn]) => `<path class="runs" d="M0-9L6.500 5H-6.500z" transform="translate(${x} ${y}) rotate(${turn})"/>`).join('')}<text class="river" x="${drawing.arrows[0][0] + 14}" y="${drawing.arrows[0][1] + 16}">Cold Creek</text><g class="ford" transform="translate(${drawing.ford})"><path d="M-13 0H13"/><text x="18" y="4">ford</text></g></g>${numbers.houses.map(house).join('')}</svg>`;
	const row = ({ name, near, away, flow, why, free }, i) => near
		? `<button type="button" data-pick="${i}" aria-pressed="${i === 2}"><b>${name}</b><span class="state${free[HALLOWEEN] ? '' : ' cut'}" data-state="${i}">${free[HALLOWEEN] ? 'free to go' : 'cut off'}</span><small><span data-flow="${i}">${flow[HALLOWEEN].toFixed(1)}</span> m³/s in the creek, <span data-reason="${i}">${why[HALLOWEEN]}</span></small></button>`
		: `<div class="far"><b>${name}</b><span class="state">not asked</span><small>${away} m from the creek, so the rule leaves it out</small></div>`;
	const receipt = ({ name, km2, points, sediment }, i) => `<dl class="why" data-why="${i}"${i === 2 ? '' : ' hidden'}><div><dt>rain falls on</dt><dd>${km2} km² of land above ${name}, shaded</dd></div><div><dt>worked out from</dt><dd>${points.toLocaleString('en')} of ${numbers.points.toLocaleString('en')} lidar points, the creek map and one rain gauge</dd></div><div><dt>with</dt><dd>textbook formulas, no AI</dd></div><div><dt>soil carried</dt><dd>index ${sediment} (a standard test plot is 1)</dd></div></dl>`;
	const data = JSON.stringify({ rain: numbers.rain, runoff: numbers.runoff, houses: numbers.houses.map(({ flow, why, free }) => ({ flow, why, free })) });
	return `<div class="rains"><div class="flood not-content" data-flood><div class="map">${map}</div><div class="side"><div class="rain"><label for="${id}-rain">Rain in a day</label><output><b data-rain>${numbers.rain[HALLOWEEN]}</b> mm</output><input id="${id}-rain" type="range" min="0" max="${numbers.rain.length - 1}" value="${HALLOWEEN}" list="${id}-days"/><small><span data-runoff>${numbers.runoff[HALLOWEEN]}</span> mm runs off, if it falls in 3 hours.<br>Halloween had 80 mm.</small></div><div class="homes">${numbers.houses.map(row).join('')}</div><label class="soiled"><input type="checkbox" data-soil/> Show where soil washes away</label></div><div class="whys">${numbers.houses.map((one, i) => (one.near ? receipt(one, i) : '')).join('')}</div><script type="application/json">${data}</script></div></div><p class="verdict"><span><b>Four offices, one answer.</b> None of them knows which house is cut off. The ground, the creek, the rain and the houses do, together.</span></p>`.replace(/\n\s*/g, '');
}
