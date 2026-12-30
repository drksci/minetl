// A Mermaid text of the docs, drawn as SVG when the site is built. It takes its colours from the page (site.css), so it follows
// the theme, and the page needs no script for it. The renderer passes over what it does not know, so a drawing that lacks an
// arrow or a word of its text is refused.
import { renderMermaidSVG } from 'beautiful-mermaid';

const RADIUS = 8;
const SPACE = { padding: 12, nodeSpacing: 28, layerSpacing: 44, componentSpacing: 28 };
const ARROW = '<marker id="arrow" viewBox="0 0 8 8" refX="6.5" refY="4" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M2 1 6.5 4 2 7" class="arrow"/></marker>';

/** The corners of a line, softened. */
function softened(points) {
	const at = points.trim().split(/\s+/).map((p) => p.split(',').map(Number));
	const toward = ([x, y], [u, v]) => {
		const length = Math.hypot(u - x, v - y) || 1;
		const r = Math.min(RADIUS, length / 2) / length;
		return `${(x + (u - x) * r).toFixed(1)} ${(y + (v - y) * r).toFixed(1)}`;
	};
	const bends = at.slice(1, -1).map((p, i) => `L${toward(p, at[i])}Q${p.join(' ')} ${toward(p, at[i + 2])}`);
	return `M${at[0].join(' ')}${bends.join('')}L${at.at(-1).join(' ')}`;
}

const letters = (text) => text.replace(/<\/?(b|i|br|text|tspan|g|rect|path|polyline|polygon|line|ellipse|circle|svg)\b[^>]*>|&(amp|lt|gt|quot|#\w+);|[^\p{L}\p{N}]/gu, '');

/** What the text says and the drawing does not. */
function missing(text, svg) {
	const drawn = letters(svg.replace(/<(style|defs)[\s\S]*?<\/\1>/g, ''));
	const said = /^\s*(sequence|state)Diagram/.test(text)
		? [...text.matchAll(/^\s*(?:Note|\S+\s*-).*?:\s*(.+)$/gm)]
		: [...text.matchAll(/\|"?([^|"\n]+)"?\||"([^"]+)"/g)];
	// a table of a data model, which the renderer leaves out when it knows no way to place it
	if (/^\s*erDiagram/.test(text)) said.push(...[...text.matchAll(/^\s*(\w+)\s+\S*--\S*\s+(\w+)/gm)].flatMap(([, a, b]) => [[, a], [, b]]));
	const lost = said.map((m) => m[1] ?? m[2]).filter((words) => !drawn.includes(letters(words)));
	if (/^\s*flowchart/.test(text)) {
		const arrows = text.replace(/"[^"]*"|\|[^|]*\|/g, '').match(/<?-->|---|\.->/g)?.length ?? 0;
		const lines = svg.match(/class="edge"/g)?.length ?? 0;
		if (lines < arrows) lost.push(`${arrows} arrows, of which ${lines} are drawn`);
	}
	return lost;
}

export function draw(text, label) {
	const svg = renderMermaidSVG(text, { bg: 'var(--sl-color-bg)', fg: 'var(--sl-color-white)', transparent: true, ...SPACE });
	const lost = missing(text, svg);
	if (lost.length) throw new Error(`a drawing under "${label}" lacks: ${lost.join('; ')}`);
	const drawn = svg
		.replace(/<style>[\s\S]*?<\/style>/, '')
		.replace('</defs>', `${ARROW}</defs>`)
		// a group is one box with its name in it, not a box with a bar
		.replace(/(<g class="subgraph"[^>]*>\s*<rect[^>]*>)\s*<rect[^>]*>/g, '$1')
		.replace(/rx="0" ry="0"/g, `rx="${RADIUS}" ry="${RADIUS}"`)
		.replace(/<polyline class="edge"([^>]*?) points="([^"]*)"([^>]*)>/g, (_, before, points, after) => `<path class="edge"${before} d="${softened(points)}"${after}>`)
		.replace(/(<g class="edge-label"[^>]*>\s*<rect[^>]*?) stroke="[^"]*"/g, '$1')
		.replace(/url\(#arrowhead(-start)?\)/g, 'url(#arrow)')
		.replace(/<svg ([^>]*?) style="[^"]*"/, `<svg $1 role="img" aria-label="${label.replace(/[<>"&]/g, '')}: drawing"`)
		.replace(/\s*\n\s*/g, ''); // one line: Markdown ends HTML at an empty one
	return `<figure class="drawing not-content" tabindex="0">${drawn}</figure>`;
}
