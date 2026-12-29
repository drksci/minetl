// One picture that changes: the Old Mill's gaps, from the plan of an answer to the filled one. On the left lies what there is to
// read, on the right the answer, and a thread runs from each value to where it is from. It is drawn twice, for a wide and a narrow
// page. No script: a radio button for each step, and whatever has the class `on-2` is
// seen in step 2. `soon`, `later` and `timed` come in while a step plays.

import { ICONS, mark, sure } from './parts.mjs';

const on = (...steps) => steps.map((n) => `on-${n}`).join(' ');
const text = (x, y, words, kind = '', more = '') => `<text x="${x}" y="${y}" class="${kind}" ${more}>${words}</text>`;
const box = (x, y, w, h, kind = '', r = 3) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" class="${kind}"/>`;
const icon = (x, y, how, size = 14) => `<g transform="translate(${x - size / 2} ${y - size / 2}) scale(${size / 16})" class="icon">${ICONS[how]}</g>`;

/** The Town Hall's list, with one empty cell. */
const ledger = (x, y, widths, here = 3) => {
	const total = widths.reduce((a, b) => a + b);
	const rows = [['HOUSE_NM', 'GHOST_CT', 'HT_FT', 'STATUS'], ['RAVEN HALL', '3', '30', 'HAUNTED'], ['GLOOM COTTAGE', '13', '18', 'HAUNTED'], ['OLD MILL', '', '41', 'HAUNTED']];
	const left = widths.map((_, i) => x + widths.slice(0, i).reduce((a, b) => a + b, 0));
	return `<g class="ledger">${text(x, y - 9, 'Town Hall, a list', 'title')}${box(x, y, total, 98, 'paper', 5)}<path class="own-band" d="M${x} ${y + 24}v-19a5 5 0 0 1 5-5h${total - 10}a5 5 0 0 1 5 5v19z"/>${box(x, y + 24.5 * here, total, 24, 'here', 0)}${rows
		.map((row, r) => row.map((cell, c) => text(left[c] + 8, y + 16 + r * 24.500, cell, r ? 'mono' : 'mono head')).join('')).join('')}<path class="rule" d="${[24, 49, 74].map((dy) => `M${x} ${y + dy}h${total}`).join('')}${left.slice(1).map((lx) => `M${lx} ${y}v98`).join('')}"/>${box(left[1] + 5, y + 79, widths[1] - 10, 14, 'hole')}</g>`;
};

/** The letter that the Ghost Society keeps, as a scan. */
const letter = (x, y) => `<g class="letter" transform="rotate(-2.200 ${x + 90} ${y + 80})">${text(x, y - 9, 'A letter of 1987, page 2', 'title')}<path class="paper" d="M${x} ${y}h164l20 20v138h-184z"/><path class="fold" d="M${x + 164} ${y}v20h20z"/>
	${box(x + 82, y + 40, 40, 18, `glow ${on(4)}`)}${box(x + 82, y + 40, 40, 18, `glow soon ${on(3)}`)}${box(x + 108, y + 131, 60, 18, `glow violet ${on(4)}`)}${box(x + 108, y + 131, 60, 18, `glow violet later ${on(3)}`)}
	${text(x + 14, y + 29, 'Dear Town Hall,', 'hand')}${text(x + 14, y + 54, 'We counted', 'hand', 'textLength="64"')}${text(x + 85, y + 54, 'seven', 'hand strong', 'textLength="34"')}${text(x + 14, y + 76, 'on the stairs last night.', 'hand')}${text(x + 14, y + 98, 'Come and take them', 'hand')}${text(x + 14, y + 120, 'out of my mill.', 'hand')}${text(x + 112, y + 145, 'M. Moss', 'hand strong')}</g>`;

/** A way to make a value: its mark, its name, and its budget as dots. */
const way = (x, y, how, name, budget, kind, side) => {
	const dots = Array.from({ length: budget }, (_, i) => `<circle cx="${side ? x + 23 + i * 7 : x - (budget - 1) * 3.500 + i * 7}" cy="${side ? y + 9 : y + 38}" r="2.200"/>`).join('');
	return `<g class="way ${kind}"><circle class="halo" cx="${x}" cy="${y}" r="21"/><circle class="disc" cx="${x}" cy="${y}" r="15"/>${icon(x, y, how)}${text(side ? x + 21 : x, side ? y + 1 : y + 29, name, 'name', side ? '' : 'text-anchor="middle"')}<g class="dots">${dots}</g></g>`;
};

/** A thread from a paper to a value. */
const thread = (path, kind, steps) => `<path class="thread ${kind} ${steps}" d="${path}" pathLength="100"/>`;

/** The answer: one line for each field that the query asks for. */
const answer = (x, y, w, gap, left, right) => {
	const fields = [
		['name', 'OLD MILL', 'stated', 70, right],
		['status', 'HAUNTED', 'stated', 62, right],
		['height_m', '12.5', 'formula', 30, right],
	];
	const at = (i) => y + 47 + i * gap;
	const say = (i, words, kind, steps) => text(x + w - 14, at(i) + 4, words, `note ${kind} ${steps}`, 'text-anchor="end"');
	const port = (i, kind, side) => `<circle class="port ${kind}" cx="${side}" cy="${at(i)}" r="3.500"/>`;
	const v = x + 93;
	return `<g class="answer">${box(x, y, w, gap * 5 + 52, 'paper', 9)}${text(x + 14, y + 23, 'house {', 'mono dim')}${fields
		.map(([key, value, how, width, side], i) => `${text(x + 24, at(i) + 4, key, 'mono')}${box(v, at(i) - 5, width, 10, `skeleton ${on(1)}`)}${text(v, at(i) + 5, value, `value ${on(2, 3, 4)}`)}${say(i, how, how, '')}${port(i, how, side)}`).join('')}
	${box(x + 1, at(3) - gap / 2 + 1, w - 2, gap * 2 - 2, `lit ${on(3, 4)}`, 0)}${text(x + 24, at(3) + 4, 'ghosts', 'mono')}${box(v, at(3) - 7, 26, 14, `hole ${on(1, 2)}`)}${box(v, at(3) - 7, 26, 14, `wait till-soon ${on(3)}`)}${text(v, at(3) + 6, '7', `value big soon ${on(3)}`)}${text(v, at(3) + 6, '7', `value big ${on(4)}`)}
	${say(3, '2 ways to fill', 'gold', on(1, 2))}${say(3, 'reading…', 'gold till-soon', on(3))}${say(3, 'read', 'gold soon', on(3))}${say(3, 'read, 0.94', 'gold', on(4))}${port(3, 'read', left)}
	${text(x + 24, at(4) + 4, 'owner', 'mono')}${box(v, at(4) - 7, 56, 14, `hole ${on(1, 2)}`)}${box(v, at(4) - 7, 56, 14, `wait violet till-later ${on(3)}`)}${text(v, at(4) + 5, 'M. Moss', `value later ${on(3)}`)}${text(v, at(4) + 5, 'M. Moss', `value ${on(4)}`)}${say(4, '1 way to fill', 'ai', on(1, 2))}${say(4, 'asking…', 'ai till-later', on(3))}${say(4, 'AI', 'ai later', on(3))}${say(4, 'AI, 0.8', 'ai', on(4))}${port(4, 'ai', left)}
	${text(x + 14, y + gap * 5 + 43, '}', 'mono dim')}</g>`;
};

/** All the threads of one drawing. A proposed way is dashed, one at work runs, and a used one is whole. */
const threads = (p) =>
	`${thread(p.name, 'stated', '')}${thread(p.status, 'stated', '')}${thread(p.height, 'formula', '')}${thread(p.owner, 'ai plan', on(1, 2))}${thread(p.owner, 'ai run', on(3))}${thread(p.owner, 'ai done', on(4))}${thread(p.second, 'ai plan', on(1, 2))}${thread(p.ghosts, 'read plan', on(1, 2))}${thread(p.ghosts, 'read run', on(3))}${thread(p.ghosts, 'read done', on(4))}`;

const WIDE = {
	name: 'M276 104C390 104 380 67 484 67', status: 'M276 110C390 110 380 103 484 103', height: 'M276 116C330 118 345 150 378 150S430 139 484 139',
	ghosts: 'M214 246C290 236 310 236 378 236S440 175 484 175', second: 'M214 300C290 318 310 322 378 322S440 180 484 180', owner: 'M214 306C290 324 310 328 378 328S440 211 484 211',
};
const NARROW = {
	name: 'M232 118C232 250 306 250 306 330V384Q306 402 292 402', status: 'M250 118C250 250 317 240 317 330V418Q317 436 292 436', height: 'M268 118C268 170 316 180 316 226C316 260 329 270 329 330V452Q329 470 292 470',
	ghosts: 'M70 300C70 320 62 322 62 336C62 370 36 356 36 392V486Q36 504 50 504', second: 'M36 300C36 320 22 322 22 336C22 380 28 380 28 400V492Q28 508 50 508', owner: 'M30 300C30 320 18 322 18 336C18 380 12 380 12 400V520Q12 538 50 538',
};
const wide = `<svg class="wide" viewBox="0 0 750 392" role="img" aria-label="Threads from the Town Hall's list and from a letter to the five fields of an answer">${threads(WIDE)}${ledger(4, 26, [96, 66, 48, 62])}${letter(18, 206)}${way(378, 150, 'formula', 'a formula', 0, 'formula')}${way(378, 236, 'reading', 'read the scan', 3, 'read')}${way(378, 325, 'model', 'ask an AI model', 6, 'ai')}${answer(484, 20, 262, 36, 484, 484)}</svg>`;
const narrow = `<svg class="narrow" viewBox="0 0 340 582" role="img" aria-label="Threads from the Town Hall's list and from a letter to the five fields of an answer">${threads(NARROW)}${ledger(2, 20, [110, 78, 60, 88])}${letter(8, 152)}${way(316, 226, 'formula', '', 0, 'formula')}${way(62, 336, 'reading', '', 0, 'read')}${way(20, 336, 'model', '', 0, 'ai')}${text(92, 332, 'read the scan, budget 3', 'name')}${text(92, 348, 'or ask an AI model, 6', 'name')}${answer(50, 355, 242, 34, 50, 292)}</svg>`;

/** The work as it is done, one line for each thing, as a client hears it. */
const EVENTS = [
	['fetch', '<code>letters/old-mill.pdf</code>', '2 pages, kept'],
	['read', 'page 2 of the scan', '<span>“We counted <b>seven</b> on the stairs”</span>'],
	['fill', '<code>ghosts</code> = <b>7</b>', `${sure(0.94)}${mark('reading')}`],
	['ask', '<code>claude-haiku-5-5</code>, “Who owns the mill?”', '<code class="typed">{ "owner": "M. Moss" }</code>'],
	['check', 'are those words on the page?', 'yes, page 2'],
	['fill', '<code>owner</code> = <b>M. Moss</b>', `${sure(0.8)}${mark('model')}`],
	['done', '2 gaps filled, budget 9 of 9', 'kept for everyone'],
];
const live = `<div class="stream"><header><b>Live</b><small>what a client hears, such as an AI agent over MCP</small></header><ol>${EVENTS.map(([verb, what, came], i) => `<li style="--i:${i}"><i></i><code>${verb}</code><span>${what}</span><span class="came">${came}</span></li>`).join('')}</ol></div>`;

/** What a value brings with it, for each kind of polyfill. */
const receipt = (key, value, how, n, rows) => `<div class="receipt ${how}"><header><span><code>${key}</code> <b>${value}</b></span>${mark(how)}</header><dl>${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}<div><dt>confidence</dt><dd>${sure(n)}</dd></div></dl></div>`;
const receipts = `<div class="receipts">${[
	receipt('height_m', '12.5', 'formula', 1, [['by', 'feet-to-metres'], ['with', '<code>HT_FT * 0.3048</code>'], ['from', 'Town Hall, row 3: 41'], ['at', 'every run']]),
	receipt('ghosts', '7', 'reading', 0.94, [['by', 'ghosts-from-letters'], ['with', 'a text reader (OCR), version 5'], ['from', 'old-mill.pdf, page 2: “seven”'], ['at', '29 December, 09:14']]),
	receipt('owner', 'M. Moss', 'model', 0.8, [['by', 'owner-from-letters-ai'], ['with', 'claude-haiku-5-5, prompt 3'], ['from', 'old-mill.pdf, page 2: “M. Moss”'], ['at', '29 December, 09:14']]),
].join('')}</div>`;
let drawn = 0;
/** The steps as a slim bar, the query of each, the drawing, and a sentence. */
const frame = (steps, drawing) => {
	const name = `scene${drawn++}`;
	return `<div class="tabs stages scene">${steps.map(([title], i) => `<input type="radio" name="${name}" id="${name}-${i}"${i ? '' : ' checked'}><label for="${name}-${i}">${title}</label>`).join('')}<div class="paint"><div class="says">${steps.map(([, asks], i) => `<p class="ask ${on(i + 1)}"><code>${asks}</code></p>`).join('')}</div>${drawing}${steps.map(([, , , more], i) => (more ? `<div class="only-${i + 1}">${more}</div>` : '')).join('')}<div class="says">${steps.map(([, , note], i) => `<p class="verdict ${on(i + 1)}"><span>${note}</span>${steps[i + 1] ? `<label class="next" for="${name}-${i + 1}">${steps[i + 1][0]} →</label>` : ''}</p>`).join('')}</div></div></div>`.replace(/\n\s*/g, '');
};
const word = (text) => `<b>${text}</b>`;

/** A house whose gaps are filled. It has names of its own each time, so that a page can hold it more than once. */
export const scene = () => frame([
	['Check', `house(id: 3) ${word('{ cells }')}`, '<b>What would come back?</b> Without the values, the answer is its own plan. Each gap proposes its polyfills, with their budget in dots.'],
	['Read', 'house(id: 3)', '<b>What is known comes at once.</b> A formula is worked out for every house, so its value is there. The other gaps keep their proposals.'],
	['Live', `house(id: 3, ${word('budget: 9')}) { … ${word('@defer')} }`, '<b>The same query, with a budget.</b> What is known comes first. The rest follows in the same answer, step by step.', live],
	['Pulled', 'house(id: 3)', '<b>Now it is known.</b> Every fill has a receipt: which rule, with what, from where, when, and how sure.', receipts],
], wide + narrow);

/** The visitors' book: four pages, of which three tell of a ghost. */
const PAGES = [
	[['12 May 1986.', 'A cold hand', 'on the lamp.'], ['Old Mill', '12 May 1986', '“A cold hand on the lamp”', 0.92]],
	[['3 June. The piano', 'played. Nobody', 'was there.'], ['Raven Hall', '3 June 1986', '“The piano played”', 0.88]],
	[['Nothing at all.', 'Very nice tea.'], null],
	[['Halloween! Three', 'grey ladies on', 'the stairs.'], ['Gloom Cottage', '31 October 1986', '“Three grey ladies”', 0.9]],
];
const START = [0.4, 1.4, 2.4, 3.4];
const timed = (seconds) => `style="--t:${seconds}s"`;
/** One page of the book. In step 2 all are read before anything is shown, in step 3 each gives its row at once. */
const page = (x, y, i) => {
	const [words, row] = PAGES[i];
	const lit = (steps, seconds) => `<rect x="${x}" y="${y}" width="128" height="86" rx="3" class="scan timed ${row ? '' : 'none'} ${on(steps)}" ${timed(seconds)}/>`;
	return `<g>${box(x, y, 128, 86, 'paper leaf')}${lit(2, 0.4 + i * 0.35)}${lit(3, START[i])}${words.map((w, k) => text(x + 11, y + 25 + k * 18, w, 'hand small')).join('')}${text(x + 117, y + 78, i + 1, 'folio', 'text-anchor="end"')}</g>`;
};
const table = (x, y, w) => {
	const rows = PAGES.map(([, row], i) => [row, i]).filter(([row]) => row);
	const row = ([house, when, what, n], i, k, steps, seconds) => {
		const top = y + 34 + k * 50;
		return `<g class="timed ${on(steps)}" ${timed(seconds)}>${text(x + 14, top + 21, house, 'value')}${text(x + w - 14, top + 21, `page ${i + 1}`, 'note ai', 'text-anchor="end"')}${text(x + 14, top + 38, `${what}, ${when}`, 'note')}${text(x + w - 14, top + 38, `${n} sure`, 'note', 'text-anchor="end"')}</g>`;
	};
	return `<g class="answer">${box(x, y, w, 194, 'paper', 9)}${text(x + 14, y + 22, 'sightings', 'mono')}${text(x + w - 14, y + 22, '4 pages not read, budget 24', `note ai ${on(1)}`, 'text-anchor="end"')}${text(x + w - 14, y + 22, '3 rows, from 4 pages', `note timed ${on(2)}`, `text-anchor="end" ${timed(3)}`)}${text(x + w - 14, y + 22, 'arriving…', `note till ${on(3)}`, `text-anchor="end" ${timed(4.6)}`)}${text(x + w - 14, y + 22, '3 rows, from 4 pages', `note timed ${on(3)}`, `text-anchor="end" ${timed(4.6)}`)}<path class="rule" d="${[34, 84, 134].map((d) => `M${x} ${y + d}h${w}`).join('')}"/>${rows
		.map(([r, i], k) => `<g class="${on(1)}">${box(x + 14, y + 47 + k * 50, 88, 10, 'hole')}${box(x + 14, y + 64 + k * 50, 170, 8, 'hole')}</g><g class="till ${on(2)}" ${timed(3)}>${box(x + 14, y + 47 + k * 50, 88, 10, 'wait violet')}${box(x + 14, y + 64 + k * 50, 170, 8, 'wait violet')}</g>${row(r, i, k, 2, 3)}${row(r, i, k, 3, START[i] + 0.7)}`).join('')}</g>`;
};
const flow = (paths, out) => `${[...paths, ...out].map((d) => `${thread(d, 'ai plan', on(1))}${thread(d, 'ai run', on(2, 3))}`).join('')}`;
const wideBook = `<svg class="wide" viewBox="0 0 750 232" role="img" aria-label="Four pages of a visitors' book, read by an AI model into a table of sightings">${flow(['M272 68C304 68 300 112 340 112', 'M272 172C302 172 290 119 340 118'], ['M340 115C372 115 372 78 408 78', 'M340 115H408', 'M340 115C388 115 378 172 408 172'])}${text(4, 14, 'The Ghost Society, a visitors’ book', 'title')}${page(4, 26, 0)}${page(144, 26, 1)}${page(4, 124, 2)}${page(144, 124, 3)}${way(340, 115, 'model', 'ask AI', 6, 'ai')}${table(408, 22, 338)}</svg>`;
const narrowBook = `<svg class="narrow" viewBox="0 0 340 500" role="img" aria-label="Four pages of a visitors' book, read by an AI model into a table of sightings">${flow(['M104 214C104 236 170 226 170 252', 'M236 214C236 236 170 226 170 252'], ['M170 252V306'])}${text(36, 14, 'The Ghost Society, a visitors’ book', 'title')}${page(36, 26, 0)}${page(176, 26, 1)}${page(36, 124, 2)}${page(176, 124, 3)}${way(170, 252, 'model', 'ask an AI model', 6, 'ai', true)}${table(2, 300, 336)}</svg>`;

/** A table that is read out of documents, asked for in the three ways of GraphQL. */
export const book = () => frame([
	['Lazy', 'sightings(first: 10)', '<b>Nothing is read, and nobody waits.</b> The answer says that four pages could be, and what it would take.'],
	['Sync', `sightings(first: 10, ${word('budget: 24')})`, '<b>The answer waits until it is whole.</b> Right for a report, or a job at night.'],
	['Async', `sightings(first: 10, ${word('budget: 24')}) ${word('@stream')}`, '<b>Each row is sent as its page is read.</b> Page 3 has no ghost. That is an answer too, so nobody asks a model about it again.'],
], wideBook + narrowBook);

/** The Tourist Board's map of the county, with a card at Raven Hall. */
const county = (x, y, w) => `<g>${text(x, y - 9, 'Tourist Board, a map', 'title')}${box(x, y, w, 112, 'paper leaf', 5)}<path class="river" d="M${x + 1} ${y + 84}C${x + 60} ${y + 64} ${x + 74} ${y + 108} ${x + 132} ${y + 92}S${x + 210} ${y + 70} ${x + w - 1} ${y + 96}"/><path class="road" d="M${x + 34} ${y + 111}C${x + 30} ${y + 70} ${x + 50} ${y + 62} ${x + 38} ${y + 1}M${x + 38} ${y + 40}C${x + 90} ${y + 88} ${x + 170} ${y + 84} ${x + w - 1} ${y + 66}"/>${[[x + 150, y + 94], [x + 226, y + 84]].map(([px, py]) => `<circle class="spot" cx="${px}" cy="${py}" r="3.500"/>`).join('')}<path class="pin" d="M${x + 38} ${y + 45}c-9 -11 -11 -15 -11 -20a11 11 0 0 1 22 0c0 5 -2 9 -11 20z"/><circle class="eye" cx="${x + 38}" cy="${y + 25}" r="3.500"/>${box(x + 58, y + 11, w - 70, 48, 'paper', 6)}${text(x + 69, y + 31, 'Raven Hall (Haunted!)', 'value')}${text(x + 69, y + 48, '13 ghosts, best seen at midnight', 'note')}</g>`;

/** One house out of two lists: what is shown, what is kept beside it, and why they are one. */
const house = (x, y, w, left, right) => {
	const line = (dy, key, value, note, kind, side) => `${key ? text(x + 22, y + dy + 4, key, 'mono') : ''}${text(x + (key ? 92 : 22), y + dy + 5, value, key ? 'value' : 'kept')}${text(x + w - 14, y + dy + 4, note, `note ${kind}`, 'text-anchor="end"')}<circle class="port ${kind}" cx="${side}" cy="${y + dy}" r="3.500"/>`;
	return `<g class="answer">${box(x, y, w, 258, 'paper', 9)}${box(x + 1, y + 224, w - 2, 33, 'lit', 8)}${text(x + 14, y + 24, 'One house', 'title')}
	${line(48, 'name', 'RAVEN HALL', 'Town Hall', 'stated', right)}${line(82, 'ghosts', '3', 'Town Hall', 'stated', right)}${line(116, 'height_m', '9.1', 'from 30 feet', 'formula', right)}
	<path class="rule" d="M${x} ${y + 138}h${w}"/>${text(x + 14, y + 158, 'Also said, and kept', 'title')}${line(180, '', '13 ghosts', 'Tourist Board', 'other', left)}${line(205, '', 'Raven Hall (Haunted!)', 'Tourist Board', 'other', left)}
	${line(241, '', '11 m apart, same name', 'so one house', 'gold', left)}</g>`;
};
const draw = (paths) => paths.map(([kind, d]) => thread(d, kind, '')).join('');
const wideTwins = `<svg class="wide" viewBox="0 0 750 282" role="img" aria-label="Raven Hall in the Town Hall's list and on the Tourist Board's map, with threads to one record that names who said each value">${draw([
	['other', 'M276 190C380 190 380 192 484 192'], ['other', 'M276 200C380 200 380 217 484 217'],
	['match', 'M276 72C330 78 306 253 363 253'], ['match', 'M276 222C322 222 322 253 363 253'], ['match', 'M393 253H484'],
	['stated', 'M276 58C380 58 380 60 484 60'], ['stated', 'M276 63C372 63 388 94 484 94'], ['formula', 'M276 68C330 72 330 128 363 128'], ['formula', 'M393 128H484'],
])}${ledger(4, 26, [96, 66, 48, 62], 1)}${county(4, 158, 272)}${way(378, 128, 'formula', 'feet to metres', 0, 'formula')}<g class="way match"><circle class="disc" cx="378" cy="253" r="15"/><path class="tick" d="M371 253l5 5 9 -10"/></g>${house(484, 12, 262, 484, 484)}</svg>`;
const narrowTwins = `<svg class="narrow" viewBox="0 0 340 566" role="img" aria-label="Raven Hall in the Town Hall's list and on the Tourist Board's map, with threads to one record that names who said each value">${draw([
	['other', 'M44 264V466Q44 482 50 482'.replaceAll('44', '34')], ['other', 'M22 264V491Q22 507 50 507'], ['match', 'M10 264V527Q10 543 50 543'], ['match', 'M332 118V527Q332 543 302 543'],
	['stated', 'M290 118V280C290 300 312 300 312 320V334Q312 350 302 350'], ['stated', 'M304 118V270C304 290 318 296 318 316V368Q318 384 302 384'], ['formula', 'M318 118V400Q318 418 302 418'.replaceAll('318', '325')],
])}${ledger(2, 20, [110, 78, 60, 88], 1)}${county(2, 152, 272)}${house(50, 302, 252, 50, 302)}</svg>`;

/** Two lists in, one house out. It has no steps. */
export const twins = () => `<div class="scene still"><div class="paint">${wideTwins}${narrowTwins}<p class="verdict"><span><b>Nothing is overwritten.</b> Every value says who said it, and the answer that was not chosen is kept.</span></p></div></div>`.replace(/\n\s*/g, '');
