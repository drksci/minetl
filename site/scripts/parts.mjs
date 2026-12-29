// What the guide's figures are made of: a chip, a card, a wire, a tree. As HTML that takes its colours from the page
// (src/styles/figures.css). One colour has one meaning in all of them: blue is a publisher's own word, yellow is the shared
// vocabulary, violet is an AI model.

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
export const level = (share, text) => `<span class="level"><i style="width:${share}%"></i></span>${text}`;
export const tick = (yes, text) => `<span class="tick${yes ? ' yes' : ''}" aria-hidden="true">${yes ? '✓' : '✕'}</span>${text}`;
/** Products across and a few questions down, to be read at a glance. */
export const glance = (names, rows) =>
	`<table class="glance"><thead><tr><td></td>${names.map((n) => `<th scope="col">${n}</th>`).join('')}</tr></thead><tbody>${rows
		.map(([what, note, ...values]) => `<tr><th scope="row">${what}<small>${note}</small></th>${values.map((v, i) => `<td data-name="${names[i]}">${v}</td>`).join('')}</tr>`)
		.join('')}</tbody></table>`;
/** Views of one drawing, one at a time. No script: a radio button for each. */
export const tabs = (name, views) =>
	`<div class="tabs">${views.map(([title, , , kind = ''], i) => `<input type="radio" name="${name}" id="${name}-${i}"${i ? '' : ' checked'}><label class="${kind}" for="${name}-${i}">${title}</label>`).join('')}${views
		.map(([, html, note]) => `<div class="view">${html}<p class="verdict"><span>${note}</span></p></div>`)
		.join('')}</div>`;
export const LANES = ['Bytes', 'Table', 'Statements', 'Match', 'Values', 'Publish'];
export const ripple = (states) =>
	`<ol class="lanes">${states.map(([what, state], i) => `<li class="${state || 'idle'}"><b>${LANES[i]}</b><i></i><small>${what}</small></li>`).join('')}</ol>`;
export const squares = (n, on) => `<span class="squares">${Array.from({ length: n }, (_, i) => `<i${i < on ? ' class="on"' : ''}></i>`).join('')}</span>`;
/** A query as the skeleton of its answer: one line for each field, what stands beside it, and how it came. */
export const line = (depth, key, cell = '', tag = '', kind = '') => `<li class="${kind}" style="--d:${depth}"><code>${key}</code><span class="cell">${cell}</span><span class="tag">${tag}</span></li>`;
export const bone = (width, kind = '') => `<i class="bone ${kind}" style="--w:${width}rem"></i>`;
export const STATED = chip('stated', 'stated');
export const WORKED = chip('worked', 'worked out');
/** What a caller sees: the request, the tree as it is then, and the header that matters. */
export const tree = (lines, verb, address, foot) =>
	`<div class="live"><p class="req"><b>${verb}</b><code>${address}</code></p><ul>${lines.join('')}</ul>${foot ? `<p class="res">${foot.map((f) => `<code>${f}</code>`).join('')}</p>` : ''}</div>`;
export const offer = (what, budget, first) => line(2, '', `${what}`, `budget ${budget}`, `offer${first ? ' first' : ''}`);
