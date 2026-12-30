// What the guide's figures are made of: a chip, a card, a wire, a tree. As HTML that takes its colours from the page
// (src/styles/figures.css). One colour has one meaning in all of them: blue is a publisher's own word, yellow is the shared
// vocabulary, violet is an AI model.

import { BASE } from './pages.mjs';

export const chip = (kind, text) => `<span class="chip ${kind}">${text}</span>`;
export const own = (text) => chip('own', text);
export const shared = (text) => chip('shared', text);
export const ai = (text) => chip('ai', text);
export const good = (text) => chip('good', text);
export const bad = (text) => chip('bad', text);
export const quiet = (text) => chip('quiet', text);
export const wire = (label = '') => `<span class="wire">${label ? `<em>${label}</em>` : ''}</span>`;
export const head = (title, note = '') => `<header><b>${title}</b>${note ? `<small>${note}</small>` : ''}</header>`;
export const card = (kind, title, note, body) => `<section class="card ${kind}">${head(title, note)}${body}</section>`;
export const facts = (rows) => `<dl>${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>`;
export const bar = (share, label, kind = '') => `<span class="bar ${kind}"><i style="width:${share}%"></i><b>${label}</b></span>`;
export const KEY = '<p class="key"></p>';
/** The key, with the colours that the figure uses and no other. */
export const keyed = (html) => {
	const used = [['own', own('publisher’s word')], ['shared', shared('shared vocabulary')], ['ai', ai('AI model')]].filter(([kind]) => html.includes(`"chip ${kind}"`));
	return html.replace(KEY, used.length > 1 ? `<p class="key">${used.map(([, chip]) => chip).join('')}</p>` : '');
};

export const said = (by, more) => `<small class="said">${by}${more ? ` · also said: ${more}` : ''}</small>`;

/** One row of the mapping: a column, what is done, what it means. */
export const mapped = (column, value, does, means, result) =>
	`<div class="row"><span>${own(column)}<code>${value}</code></span>${wire(does)}<span>${means}<code>${result}</code></span></div>`;

export const step = (n, title, kind, body) => `<li class="card ${kind}">${head(title, n)}${body}</li>`;

/** Two lines of words: what it is, and a note under it. */
export const say = (title, note = '', kind = '') => `<span class="say ${kind}"><b>${title}</b>${note ? `<small>${note}</small>` : ''}</span>`;
/** One row of a comparison: this, a wire, that. */
export const pair = (left, does, right, kind = '') => `<div class="row ${kind}"><span>${left}</span>${wire(does)}<span>${right}</span></div>`;
export const pairs = (top, rows) => `<div class="rows"><div class="row top"><span>${top[0]}</span><span></span><span>${top[1]}</span></div>${rows.join('')}</div>`;
export const set = (text) => `<span><code>${text}</code></span>`;
/** Numbered steps, so many to a row. */
export const flow = (n, items) => `<ol class="steps n${n}">${items.map(([title, body, kind = ''], i) => step(String(i + 1), title, kind, `<p>${body}</p>`)).join('')}</ol>`;
/** Cards joined by arrows, so many to a row. */
export const chain = (n, items) => `<ol class="chain n${n}">${items.map(([what, a, b = '']) => `<li class="card">${head(what)}<p>${a}</p>${b ? `<small>${b}</small>` : ''}</li>`).join('')}</ol>`;
export const seq = (items) => `<p class="seq">${items.map((i) => `<span>${i}</span>`).join('')}</p>`;
export const list = (items) => `<ul class="list">${items.map((i) => `<li>${i}</li>`).join('')}</ul>`;
export const cols = (n, cards) => `<div class="cols n${n}">${cards.join('')}</div>`;

/** A link inside a figure, to a page of someone else's. */
export const to = (href, text) => `<a href="${href}">${text}</a>`;
/** So many dots, a bar, or a tick, each with its words. */
export const count = (n, text) => `<span class="dots">${'<i></i>'.repeat(n)}</span>${text}`;
export const tick = (yes, text) => `<span class="tick${yes ? ' yes' : ''}" aria-hidden="true">${yes ? '✓' : '✕'}</span>${text}`;
/** A total, and what it is made of. */
export const sum = (total, of = '', bar = '') => `<b>${total}</b>${of && `<small>${of}</small>`}${bar}`;
/** Products across and a few questions down, to be read at a glance; the last rows can be totals. */
export const glance = (names, rows, totals = 0) =>
	`<table class="glance"><thead><tr><td></td>${names.map((n) => `<th scope="col">${n}</th>`).join('')}</tr></thead><tbody>${rows
		.map(([what, note, ...values], at) => `<tr${at >= rows.length - totals ? ' class="total"' : ''}><th scope="row">${what}<small>${note}</small></th>${values.map((v, i) => `<td data-name="${names[i]}">${/^<(b|span)/.test(v) ? v : `<span>${v}</span>`}</td>`).join('')}</tr>`)
		.join('')}</tbody></table>`;
/** Views of one drawing, one at a time. No script: a radio button for each. */
export const tabs = (name, views) =>
	`<div class="tabs">${views.map(([title, , , kind = ''], i) => `<input type="radio" name="${name}" id="${name}-${i}"${i ? '' : ' checked'}><label class="${kind}" for="${name}-${i}">${title}</label>`).join('')}${views
		.map(([, html, note]) => `<div class="view">${html}${note ? `<p class="verdict"><span>${note}</span></p>` : ''}</div>`)
		.join('')}</div>`;
/** The name of a stage, which one it is, and whether it is still a design. */
export const named = (name, at, of, isBuilt) => `<span class="now"><b>${name}</b>${at} of ${of}${isBuilt ? '' : ', draft'}</span>`;
/** The stages of a story: a small line of ticks to go back and forward in, and the name of the one that is shown. */
export const stagebar = (name, stages) =>
	`<div class="tabs staging" style="--n:${stages.length}">${stages.map(([title], i) => `<input type="radio" name="${name}" id="${name}-${i}" aria-label="${title}"${i ? '' : ' checked'}><label for="${name}-${i}" title="${title}"></label>`).join('')}${stages
		.map(([title, html, note, isBuilt, page], i) => `<div class="view">${named(title, i + 1, stages.length, isBuilt)}${html}${note ? `<p class="verdict"><span>${note}</span></p>` : ''}<p class="onward"><a href="${BASE}/guide/${page}/">How ${title === 'API' ? 'the API' : title} works</a>${stages[i + 1] ? `<label class="next" for="${name}-${i + 1}">${stages[i + 1][0]} →</label>` : ''}</p></div>`)
		.join('')}</div>`;
export const LANES = ['Bytes', 'Table', 'Statements', 'Match', 'Values', 'Publish'];
export const ripple = (states) =>
	`<ol class="lanes">${states.map(([what, state], i) => `<li class="${state || 'idle'}"><b>${LANES[i]}</b><i></i><small>${what}</small></li>`).join('')}</ol>`;
export const squares = (n, on) => `<span class="squares">${Array.from({ length: n }, (_, i) => `<i${i < on ? ' class="on"' : ''}></i>`).join('')}</span>`;
/** A query as the skeleton of its answer: one line for each field, what stands beside it, and how it came. */
export const line = (depth, key, cell = '', tag = '', kind = '', more = '') => {
	const row = `<code>${key}</code><span class="cell">${cell}</span><span class="tag">${tag}</span>`;
	return `<li class="${kind}" style="--d:${depth}">${more ? `<details${kind === 'new' ? ' open' : ''}><summary class="l">${row}</summary>${more}</details>` : `<div class="l">${row}</div>`}</li>`;
};
export const bone = (width, kind = '') => `<i class="bone ${kind}" style="--w:${width}rem"></i>`;
export const STATED = chip('stated', 'stated');
/** How a value was made. One mark for each, the same in every figure. */
export const HOW = {
	stated: ['stated', 'stated', 'source'],
	corrected: ['fixed', 'corrected', 'curated'],
	formula: ['worked', 'formula', 'derived'],
	read: ['read', 'read', 'derived'],
	model: ['ai', 'AI', 'inferred'],
};
export const ICONS = {
	stated: '<path d="M2.5 3.5h11v9h-11zM2.5 6.5h11M7 6.5v6"/>',
	corrected: '<path d="M3 13l.8-3.2 7-7 2.4 2.4-7 7z"/>',
	formula: '<path d="M11.5 3.2C9.400 2.500 8.600 3.600 8.300 5.500L7.300 11c-.3 1.700-1.200 2.400-2.800 1.900M5.500 7h5"/>',
	read: '<path d="M4 2.500h5.500L12.500 5.500v8H4zM6 8h4.500M6 10.500h4.500"/>',
	model: '<path d="M8 2l1.500 4.500L14 8l-4.500 1.500L8 14 6.500 9.500 2 8l4.500-1.500z"/>',
};
export const mark = (how) => `<span class="chip how ${HOW[how][0]}"><svg viewBox="0 0 16 16" aria-hidden="true">${ICONS[how]}</svg>${HOW[how][1]}</span>`;
/** How sure a value is, from 0 to 1. */
export const sure = (n) => `<span class="sure" title="confidence ${n}"><i style="--n:${n}"></i>${n}</span>`;
/** One value of an answer. It opens to say how it was made, by whom, from what, and how sure it is. */
export const value = (key, cell, { how, by, from, confidence = 1, said, polyfill }, kind = '') =>
	line(1, key, cell, `${confidence < 1 ? sure(confidence) : ''}${mark(how)}`, kind,
		`<dl class="made">${[['how', `${how}${polyfill ? ' <small>by a polyfill</small>' : ''}`], ['by', by], ['from', from], ['confidence', confidence], ...(said ? [['said', said]] : [])].map(([k, v]) => `<div><dt><code>${k}</code></dt><dd>${v}</dd></div>`).join('')}</dl>`);
/** What a caller sees: the request, the tree as it is then, and the header that matters. */
export const tree = (lines, verb, address, foot) =>
	`<div class="live"><p class="req"><b>${verb}</b><code>${address}</code></p><ul>${lines.join('')}</ul>${foot ? `<p class="res">${foot.map((f) => `<code>${f}</code>`).join('')}</p>` : ''}</div>`;
/** Work against time, from left to right. A row is its name and its pieces: when each starts, how long it takes (in hundredths), what it is and its kind. */
export const timeline = (rows) =>
	`<div class="timeline">${rows.map(([name, note, ...pieces]) => `<div><span><b>${name}</b>${note ? `<small>${note}</small>` : ''}</span><i>${pieces.map(([from, long, text = '', kind = '']) => `<em class="${kind}" style="--from:${from}%;--long:${long}%">${text}</em>`).join('')}</i></div>`).join('')}</div>`;
