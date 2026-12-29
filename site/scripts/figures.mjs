// The guide's own figures: worked examples built from a few parts (a chip, a card, a wire), as HTML that takes its colours from
// the page (src/styles/figures.css). A page shows one with a line `<!-- figure: mapping -->`. One colour has one meaning in all of
// them: blue is a publisher's own word, yellow is the shared vocabulary, violet is an AI model.

import { SITES, URANIUM } from './dots.mjs';
import { TIMES } from './examples.mjs';
import { BASE } from './pages.mjs';

const chip = (kind, text) => `<span class="chip ${kind}">${text}</span>`;
const own = (text) => chip('own', text);
const shared = (text) => chip('shared', text);
const ai = (text) => chip('ai', text);
const good = (text) => chip('good', text);
const bad = (text) => chip('bad', text);
const quiet = (text) => chip('quiet', text);
const wire = (label = '') => `<span class="wire">${label ? `<em>${label}</em>` : ''}</span>`;
const head = (title, note = '') => `<header><b>${title}</b>${note ? `<small>${note}</small>` : ''}</header>`;
const card = (kind, title, note, body) => `<section class="card ${kind}">${head(title, note)}${body}</section>`;
const facts = (rows) => `<dl>${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>`;
const bar = (share, label, kind = '') => `<span class="bar ${kind}"><i style="width:${share}%"></i><b>${label}</b></span>`;
const KEY = '<p class="key"></p>';
/** The key, with the colours that the figure uses and no other. */
const keyed = (html) => {
	const used = [['own', own('publisher’s word')], ['shared', shared('shared vocabulary')], ['ai', ai('AI model')]].filter(([kind]) => html.includes(`"chip ${kind}"`));
	return html.replace(KEY, used.length > 1 ? `<p class="key">${used.map(([, chip]) => chip).join('')}</p>` : '');
};

const STATE = [[own('occur_name'), 'MARY KATHLEEN'], [own('mine_status'), 'ABANDONED MINE'], [own('main_commodity'), 'RARE EARTH ELEMENTS'], [own('work_extent'), '… X 230M DEEP']];
const NATIONAL = [[own('name'), 'Mary Kathleen'], [own('status'), 'historic mine'], [own('commodity'), 'Rare earth oxides, Uranium …']];
const said = (by, more) => `<small class="said">${by}${more ? ` · also said: ${more}` : ''}</small>`;

/** One row of the mapping: a column, what is done, what it means. */
const mapped = (column, value, does, means, result) =>
	`<div class="row"><span>${own(column)}<code>${value}</code></span>${wire(does)}<span>${means}<code>${result}</code></span></div>`;

const step = (n, title, kind, body) => `<li class="card ${kind}">${head(title, n)}${body}</li>`;

/** Two lines of words: what it is, and a note under it. */
const say = (title, note = '', kind = '') => `<span class="say ${kind}"><b>${title}</b>${note ? `<small>${note}</small>` : ''}</span>`;
/** One row of a comparison: this, a wire, that. */
const pair = (left, does, right, kind = '') => `<div class="row ${kind}"><span>${left}</span>${wire(does)}<span>${right}</span></div>`;
const pairs = (top, rows) => `<div class="rows"><div class="row top"><span>${top[0]}</span><span></span><span>${top[1]}</span></div>${rows.join('')}</div>`;
const set = (text) => `<span><code>${text}</code></span>`;
/** Numbered steps, so many to a row. */
const flow = (n, items) => `<ol class="steps n${n}">${items.map(([title, body, kind = ''], i) => step(String(i + 1), title, kind, `<p>${body}</p>`)).join('')}</ol>`;
/** Cards joined by arrows, so many to a row. */
const chain = (n, items) => `<ol class="chain n${n}">${items.map(([what, a, b = '']) => `<li class="card">${head(what)}<p>${a}</p>${b ? `<small>${b}</small>` : ''}</li>`).join('')}</ol>`;
const seq = (items) => `<p class="seq">${items.map((i) => `<span>${i}</span>`).join('')}</p>`;
const list = (items) => `<ul class="list">${items.map((i) => `<li>${i}</li>`).join('')}</ul>`;
const cols = (n, cards) => `<div class="cols n${n}">${cards.join('')}</div>`;

/** A link inside a figure, to a page of someone else's. */
const to = (href, text) => `<a href="${href}">${text}</a>`;
/** Products across, dimensions down, in groups. A value that begins with `*` is the lightest of its row. */
const grid = (names, groups) =>
	`<div class="scroll" tabindex="0" role="region" aria-label="Comparison"><table class="grid"><thead><tr><td></td>${names.map((n) => `<th scope="col">${n}</th>`).join('')}</tr></thead>${groups
		.map(([group, rows]) => `<tbody><tr class="group"><th scope="rowgroup" colspan="${names.length + 1}">${group}</th></tr>${rows
			.map(([what, ...values]) => `<tr><th scope="row">${what}</th>${values.map((v) => `<td${v.startsWith('*') ? ' class="best"' : ''}>${v.replace(/^\*/, '')}</td>`).join('')}</tr>`)
			.join('')}</tbody>`)
		.join('')}</table></div>`;
/** Views of one drawing, one at a time. No script: a radio button for each. */
const tabs = (name, views) =>
	`<div class="tabs">${views.map(([title], i) => `<input type="radio" name="${name}" id="${name}-${i}"${i ? '' : ' checked'}><label for="${name}-${i}">${title}</label>`).join('')}${views
		.map(([, html, note]) => `<div class="view">${html}<p class="verdict"><span>${note}</span></p></div>`)
		.join('')}</div>`;
const LANES = ['Bytes', 'Table', 'Statements', 'Match', 'Values', 'Publish'];
const ripple = (states) =>
	`<ol class="lanes">${states.map(([what, state], i) => `<li class="${state || 'idle'}"><b>${LANES[i]}</b><i></i><small>${what}</small></li>`).join('')}</ol>`;
const squares = (n, on) => `<span class="squares">${Array.from({ length: n }, (_, i) => `<i${i < on ? ' class="on"' : ''}></i>`).join('')}</span>`;
const dots = () => `<svg class="dotmap" viewBox="0 0 430 385" role="img" aria-label="A dot for each part of Australia with a recorded site"><path class="grey" d="${SITES}"/><path class="pen" d="${URANIUM}"/></svg>`;
/** Cards that lead to pages, in groups. */
const gallery = (groups) =>
	groups
		.map(([title, about, items]) => `<section class="group"><header><b>${title}</b><small>${about}</small></header><div class="cards">${items
			.map(([page, what, path, picture, name]) => `<a class="tile" href="${BASE}/guide/${page.startsWith('../') ? page.slice(3) : `examples/${page}`}/"><span class="shot">${picture}</span><span class="path">${path.map((p) => `<em>${p}</em>`).join('')}</span><b>${name ?? page[0].toUpperCase() + page.slice(1)}</b><p>${what}</p><small>${TIMES[page] ?? 'guide'}</small></a>`)
			.join('')}</div></section>`)
		.join('');

export const FIGURES = {
	routing: {
		label: 'From an address to the connector that reads it',
		html: `<ol class="steps">${[
			step('1', 'Address', '', '<p>A new source starts as an address.</p><p><code>…/MapServer/12</code></p>'),
			step('2', 'Form', '', '<p>The form of the address often names the protocol.</p>'),
			step('3', 'Answer', '', '<p>If it does not, one answer of the server is looked at.</p>'),
			step('4', 'Entry', 'to', '<p>The catalogue keeps the name.</p><p><code>kind: arcgis</code></p>'),
			step('5', 'Connector', '', '<p>Every run finds the class by that name.</p>'),
		].join('')}</ol>`,
	},

	run: {
		label: 'What a run does, from start to finish',
		html: `<ol class="steps">${[
			step('1', 'Start', '', '<p>Is it alone, and is there room on the disk?</p><p><small>If not, it stops and says so.</small></p>'),
			step('2', 'Finish', '', '<p>What an earlier run left is decoded and published first.</p>'),
			step('3', 'Fetch', '', '<p>What is due, from several hosts at once and one source at a time on each.</p>'),
			step('4', 'Publish', 'to', '<p>Each source is decoded as it arrives. Many share a commit, and the unified tables follow.</p>'),
			step('5', 'Report', 'dashed', '<p>What needs a person, and why.</p>'),
		].join('')}</ol><p class="verdict"><b>3 and 4 repeat</b><span>until nothing is due</span></p>`,
	},

	checks: {
		label: 'Four questions between a publisher’s answer and the public dataset',
		html: `<ol class="steps">${[
			step('1', 'Whole?', '', `<p>Every row the publisher counts has come.</p><p>${bad('short')} refused, and tried again</p><p>${bad('far smaller')} held</p>`),
			step('2', 'Readable?', '', `<p>Each page and file can be decoded.</p><p>${bad('no')} quarantined</p>`),
			step('3', 'Familiar?', '', `<p>The columns in use are there, with the same type.</p><p>${bad('no')} held</p>`),
			step('4', 'Allowed?', '', `<p>Its terms let it be passed on, and it holds no secret.</p><p>${bad('no')} it stays here, and says why</p>`),
			step('5', 'Public', 'to', `<p>${good('passed')} it takes the place of the last good copy.</p>`),
		].join('')}</ol>`,
	},

	unify: {
		label: 'Two records of one real mine become one site',
		html: `<div class="join"><div class="stack">${card('from', 'Queensland', 'record 493659', facts(STATE))}${card('from', 'Geoscience Australia', 'record 334636', facts(NATIONAL))}</div>${wire('map, match, choose')}${card(
			'to', 'Mary Kathleen', 'one site',
			facts([
				[shared('name'), `MARY KATHLEEN${said('Queensland', 'Mary Kathleen')}`],
				[shared('status'), `ABANDONED${said('Queensland', 'CLOSED')}`],
				[shared('depth_m'), `230${said('Queensland, read from its text')}`],
				[shared('commodities'), `CU, REE, U${said('all of them')}`],
			]),
		)}</div>${KEY}`,
	},

	kinds: {
		label: 'Seven kinds of thing, and how they relate',
		html: `<div class="kinds"><div class="stack">${[
			['document', 'is about', 'a report, a plan, a map'], ['place', 'contains', 'a town, a field, a map sheet'], ['tenure', 'covers', 'a mining lease'],
		].map(([kind, does, eg]) => `<div>${card('', shared(kind), '', `<small>${eg}</small>`)}${wire(does)}</div>`).join('')}</div>${card('to', shared('site'), '', '<p>A mine, a prospect or a mineral occurrence</p>')}<div class="stack">${[
			['working', 'has', 'a shaft, an adit, a pit'], ['event', 'saw', 'a year’s production'], ['party', 'run by', 'an operator, an owner'],
		].map(([kind, does, eg]) => `<div>${wire(does)}${card('', shared(kind), '', `<small>${eg}</small>`)}</div>`).join('')}</div></div>`,
	},

	mapping: {
		label: 'Six columns of a made-up table, and what each means',
		html: `<div class="rows"><div class="row top"><span>Column and value</span><span></span><span>Meaning and value</span></div>${[
			mapped('OCC_NAME', 'NORTH SHAFT', 'as written', shared('name'), 'NORTH SHAFT'),
			mapped('DEPTH_FT', '120', 'feet to metres', shared('depth_m'), '36.6'),
			mapped('STATUS', 'ABANDONED MINE', 'code to term', shared('status'), 'ABANDONED'),
			mapped('SHAFTS', '3', 'a count of shafts', shared('working_count'), '3 × SHAFT'),
			`<div class="row off"><span>${own('OBJECTID')}<code>88213</code></span>${wire('set aside')}<span>${quiet('system')}<small>a number of their database</small></span></div>`,
			`<div class="row ask"><span>${own('WKG_CND')}<code>P / F / G</code></span>${wire('not understood')}<span>${ai('asked')}<small>poor, fair, good?</small></span></div>`,
		].join('')}</div>${KEY}`,
	},

	vocabulary: {
		label: 'Five columns that mean one thing, and one that only looks like it',
		html: `<div class="join"><div class="cloud">${[['DEPTH_FT', 'US'], ['max_depth_m', 'AU'], ['TIEFE_M', 'DE'], ['PROFONDEUR', 'FR'], ['diepte', 'NL']]
			.map(([c, at]) => `<span>${own(c)}<small>${at}</small></span>`).join('')}</div>${wire('same meaning')}${card(
			'to', shared('depth_m'), 'a property',
			`<p>The greatest depth of a mine working below the surface.</p>${facts([['unit', 'metres'], ['if sources differ', 'the largest'], ['one value within', '0.5 m'], ['known to', '5 columns, 5 countries']])}`,
		)}</div><div class="apart">${own('ORE_DEPTH')}<span>looks alike, and is kept apart: it is the depth of the <b>orebody</b>, not of the mine</span></div>${KEY}`,
	},

	inference: {
		label: 'What does this column mean? The evidence, and the answer',
		html: `<div class="join">${card('from', own('TIEFE_M'), 'a German register', facts([
			['described as', '“Tiefe des Schachtes”'], ['commonest values', '12.5, 80, 210'], ['filled', '64% of rows'], ['columns beside it', `${own('SCHACHT')} ${own('BAUJAHR')}`],
		]))}${wire('infer')}${card('model', 'The reasoning', 'kept with the answer', `${list([
			'<b>Tiefe</b> is German for depth', 'it is the depth of a <b>shaft</b>, not of the orebody', 'the values fit a mine working, in metres', 'a second look, taken blind, agrees',
		])}<p>${ai('means')} ${shared('depth_m')}</p>`)}</div>${KEY}`,
	},

	standards: {
		label: 'Ours, and the nearest idea in a standard',
		html: pairs(['In minetl', 'Nearest in a standard'], [
			`<div class="row"><span>${shared('site')}</span>${wire('compare')}<span>${say('Mine, MineralOccurrence', 'INSPIRE Mineral Resources')}</span></div>`,
			`<div class="row"><span>${shared('event')}</span>${wire('compare')}<span>${say('MiningActivity', 'INSPIRE Mineral Resources')}</span></div>`,
			`<div class="row"><span>${shared('depth_m')}</span>${wire('not a match')}<span>${say('EarthResourceDimension.depth', 'the same word, but it is the depth of the deposit, not of a shaft')}</span></div>`,
		]),
	},

	evolution: {
		label: 'Align, convert or extend',
		html: `${cols(3, [
			card('', 'Align', '', `<p>The idea is known under another name.</p><p>${own('PROFONDEUR')} → ${shared('depth_m')}</p>`),
			card('', 'Convert', '', `<p>The idea is known, in another form.</p><p>${own('120 ft')} → ${shared('36.6 m')}</p><p>${own('ABANDONED MINE')} → ${shared('ABANDONED')}</p>`),
			card('to', 'Extend', '', `<p>The idea is new, so the ontology gains it, with a definition and its evidence.</p><p>${own('SEAM_THK')} → ${shared('+ seam_thickness_m')}</p>`),
		])}${KEY}`,
	},

	bounds: {
		label: 'What each change has to pass before it goes live by itself',
		html: cols(3, [
			card('', 'Map', 'a column or a code', '<p>98% of its values fit, and at most 1 site in 1,000 shows something else.</p>'),
			card('', 'Add', 'a property or a term', '<p>It touches only values that had no meaning.</p>'),
			card('', 'Rename', '', '<p>The tables are the same but for the name.</p>'),
			card('', 'Merge', 'two into one', '<p>No record gives the two different values, and a blind second look agrees.</p>'),
			card('', 'Split', 'one into two', '<p>Every value falls on one side, and none is lost.</p>'),
			card('dashed', 'Undo', '', '<p>Always allowed. A change that fails its test later is taken back.</p>'),
		]),
	},

	versions: {
		label: 'Three versions of the ontology, and why each differs',
		html: `<ol class="steps n3">${[
			step('1', 'March', '', `<p><code class="diff">+ seam_thickness_m</code></p><p>Three sources state it, and nothing in the model fitted.</p>`),
			step('2', 'April', '', `<p><code class="diff">shaft_depth → depth_m</code></p><p>Merged: no record gave the two different values.</p>`),
			step('3', 'May', 'dashed', `<p><code class="diff">undo: OB_DEPTH is depth_m</code></p><p>A new description says that it is the orebody’s depth.</p>`),
		].join('')}</ol>`,
	},

	adaptation: {
		label: 'A new column arrives, and gets its meaning',
		html: `<ol class="steps">${[
			step('1', 'Notice', '', `<p>A source has a new column.</p><p>${own('TIEFE_M')} <code>12.5</code> <code>80</code></p>`),
			step('2', 'Propose', 'model', `<p>${ai('first look')} ${shared('depth_m')}</p><p>${ai('second, blind')} ${shared('depth_m')}</p><p>${good('they agree')}</p>`),
			step('3', 'Trial', '', `<p>Built to one side and compared.</p>${bar(99.4, '99.4% fit')}${facts([['needed to fit', '98%'], ['values lost', '0'], ['shown values changed', '0']])}`),
			step('4', 'Apply', 'to', `<p>Live, with a row that says why.</p><p><code class="diff">+ TIEFE_M is depth_m</code></p>`),
			step('5', 'Watch', 'dashed', `<p>The same trial runs on later builds.</p><p>${bad('fails')} it is undone by itself</p>`),
		].join('')}</ol>${KEY}`,
	},

	matching: {
		label: 'Are these two records the same mine?',
		html: `<div class="match">${card('from', 'MARY KATHLEEN', 'Queensland 493659', '')}<div class="near"><svg viewBox="0 0 200 84" aria-hidden="true"><circle cx="100" cy="42" r="38" class="ring"/><path d="M80 46 120 38" class="line"/><circle cx="80" cy="46" r="5" class="a"/><circle cx="120" cy="38" r="5" class="b"/></svg><b>144 m apart</b></div>${card('from', 'Mary Kathleen', 'Geoscience Australia 334636', '')}</div><ul class="proof"><li>${good('✓')} within the distance set for mines</li><li>${good('✓')} names agree: <code>mary kathleen</code> = <code>mary kathleen</code></li><li>${quiet('–')} no shared number to go by</li></ul><p class="verdict">${shared('same site')}<span>kept with its evidence: position and name</span></p><div class="apart">${card('from', 'Mary Kathleen -Tailings Dump', '0.3 km away', '')}<ul class="proof"><li>${bad('✕')} names differ: <code>mary kathleen <u>tailings dump</u></code></li><li>${quiet('kept apart')} and the reason is kept too</li></ul></div>`,
	},

	choice: {
		label: 'What was mined at Mary Kathleen? Which answer is shown, and why',
		html: `<ol class="ranks">${[
			['1', 'A person’s correction', quiet('none'), ''],
			['2', 'Publishers’ own columns', `<b class="won">uranium</b> <small>database, 1.0</small> <code>rare earths</code> <small>map service, 0.9</small>`, 'the surer one is shown', 'win'],
			['3', 'Read by a rule from a publisher’s text', quiet('not needed'), ''],
			['4', 'Inferred by a model', quiet('not asked'), ''],
		].map(([n, who, what, why, kind = '']) => `<li class="${kind}"><i>${n}</i><b>${who}</b><span>${what}</span><small>${why}</small></li>`).join('')}</ol>`,
	},

	document: {
		label: 'A line on a page becomes a value with its evidence',
		html: `<div class="join"><div class="page" aria-hidden="true"><small>cr034600, page 5</small><i></i><i></i><i class="s"></i><mark>Shaft to · 87 · 285 ft level</mark><i></i><i></i><i class="s"></i><i></i></div>${wire('read')}${card(
			'model', 'Coolum Reef', 'a statement',
			facts([[shared('depth_m'), '87'], ['quote', '“87”, under “Depth From Surface”'], ['where', 'page 5, and the place on it'], ['read by', `a rule, OCR or a ${ai('model')}, by name and version`], ['file', '<code>sha256 379cd1a6…</code>']]),
		)}</div>`,
	},

	polyfill: {
		label: 'A missing depth, looked for in the cheapest place first',
		html: `<p class="ask">${shared('depth_m')} <span>is missing for Coolum Reef, a gold mine</span></p><ol class="stairs">${[
			['The registers', 'budget 0', 'Queensland’s says “400 M LONG”, and no depth', quiet('nothing'), ''],
			['A report’s own text', 'budget 1', 'a table of old levels: “Shaft to … 87 … 285 ft level”', good('found'), 'win'],
			['OCR of a scan', 'budget 3', 'only for pages with no text', quiet('not needed'), 'off'],
			['An AI model', 'budget 6', 'only for what is still unclear', quiet('not needed'), 'off'],
		].map(([what, cost, saw, end, kind]) => `<li class="card ${kind}">${head(what)}<span class="cost">${cost}</span><p>${saw}</p>${end}</li>`).join('')}</ol><p class="verdict">${shared('depth_m')} <b>87</b><span>origin: derived · evidence: report cr034600 of 2003, page 5</span></p>`,
	},

	pages: {
		label: 'A table of 40 pages, in a week when one row changed',
		html: `<div class="counts">${[
			[40, 'pages asked for', 1], [1, 'page stored', 1], [1, 'table made again', 1], [3, 'files sent', 1],
		].map(([n, what]) => `<div><span class="dots">${Array.from({ length: n }, (_, i) => `<i${n === 1 || i === 16 ? ' class="on"' : ''}></i>`).join('')}</span><b>${n}</b><small>${what}</small></div>`).join(wire())}</div><p class="apart">${good('no change')}<span>In a week when nothing changed: <b>two small requests</b>, and nothing after it.</span></p>`,
	},

	budget: {
		label: 'The budget of a rule, added up before it starts',
		html: `<div class="bars">${[
			['Reports about 25 mines', 100, '140', ''],
			['less those already read', 36, '50 left', ''],
			['less the same file listed twice', 30, '42 left', 'good'],
		].map(([what, share, label, kind]) => `<span>${what}</span>${bar(share, label, kind)}`).join('')}</div><p class="verdict">${good('420 of 500')}<span>42 files, each with a budget of 10 (1 to fetch, 3 for OCR, 6 for a model), so it runs</span></p>`,
	},

	silence: {
		label: 'A server that leaves rows out and says nothing, with made-up figures',
		html: `<div class="split"><div>${bar(87, 'asked for 1,000 rows, got 870, and no error', 'warn')}</div><div>${bar(100, '500 of 500', 'good')}${bar(74, '370 of 500', 'warn')}</div><div>${bar(100, '250', 'good')}${bar(100, '250', 'good')}${bar(100, '250', 'good')}${bar(48, '120 of 250', 'warn')}</div></div><p class="verdict">${good('found')}<span>halves are asked for until the rows that do not come are named, and the last good table stays</span></p>`,
	},

	problem: {
		label: 'One mine in three official registers, December 2026',
		html: `${cols(3, [
			card('from told', 'State register', 'map', facts([[own('occur_name'), 'MARY KATHLEEN'], [own('main_commodity'), '<b>RARE EARTH ELEMENTS</b>'], [own('mine_status'), 'ABANDONED MINE'], [own('work_extent'), '300M LONG X 300M WIDE X 230M DEEP']])),
			card('from told', 'State database', 'file', facts([[own('Mine Name'), 'MARY KATHLEEN'], [own('Main Commodity'), '<b>URANIUM</b>'], [own('Mine Status'), 'ABANDONED MINE'], [own('WORK_EXTENT'), '300M LONG X 300M WIDE X 230M DEEP']])),
			card('from told', 'National register', 'map', facts([[own('name'), 'Mary Kathleen'], [own('commodity'), 'Rare earth oxides, Uranium, Uranium oxide'], [own('status'), 'historic mine'], ['depth', quiet('not given')]])),
		])}<p class="verdict"><b>What did it produce, and how deep is it?</b><span>Two answers from one agency, a depth inside a sentence, and a point 144 m away.</span></p>`,
	},

	origin: {
		label: 'From a published value back to the bytes that said it',
		html: `<ol class="chain">${[
			['Value', shared('depth_m'), '230'],
			['Statement', 'origin: derived', 'by the rule dimensions_v1'],
			['Column', own('work_extent'), '“… X 230M DEEP”'],
			['Row', '<code>13676</code>', 'of au_qld_minocc'],
			['Bytes', '<code>sha256 6794ba34…</code>', 'as served, 22 December 2026'],
			['Publisher', 'the state', 'and its licence'],
		].map(([what, a, b]) => `<li class="card">${head(what)}<p>${a}</p><small>${b}</small></li>`).join('')}</ol>`,
	},

	footprint: {
		label: 'What has to be running, and what it costs',
		html: `${cols(3, [
			card('', 'While it works', 'one process', list(['Python on one computer', '26 libraries, installed by one command', 'a working folder on its disk'])),
			card('to', 'When it is done', 'nothing runs', list(['Parquet files in a public repository', 'no server, no database, no queue', 'readers need no account'])),
			card('dashed', 'If you want an API', 'designed', list(['one small stateless program at the edge', 'reads the same files', 'made to fit a free plan'])),
		])}<p class="verdict">${good('0 dollars')}<span>spent on hosting and on models so far, beyond the computer and its connection</span></p>`,
	},


	demand: {
		label: 'What a reader wants decides what is worked out',
		html: `${flow(5, [
			['Ask', 'An application names the values it needs, and which origins it accepts.', 'dashed'],
			['Have', 'What is published comes back at once. Each gap says why it is empty.', 'dashed'],
			['Budget', 'A dry run counts the gaps, and adds up the budget that filling them takes.', 'dashed'],
			['Grant', 'Anything above 0 needs a signed token with a budget and an end date.', 'dashed'],
			['Fill', 'The next run takes the cheapest evidence that answers, and publishes it for everyone.', 'dashed'],
		])}<p class="verdict">${quiet('designed')}<span>None of this is built yet. Today the tables are read as files.</span></p>`,
	},

	difference: {
		label: 'Five choices that are usually made the other way',
		html: pairs(['Usually', 'In minetl'], [
			pair(say('A script for each source', 'it breaks when the server changes', 'was'), '', `${say('A connector for each protocol', 'a new source is a few lines of settings')}${good('built')}`),
			pair(say('A cleaned copy', 'what the publisher sent is gone', 'was'), '', `${say('The bytes, exactly as served', 'every table can be made again, and checked')}${good('built')}`),
			pair(say('Load everything, or nothing', 'slow servers are asked again and again', 'was'), '', `${say('Only what changed', 'a small request or two, where the publisher dates its data')}${good('built')}`),
			pair(say('A schema written first', 'each source is forced into it', 'was'), '', `${say('A vocabulary worked out from the data', 'a model proposes, and a trial decides')}${quiet('designed')}`),
			pair(say('One merged value', 'the other answers are lost', 'was'), '', `${say('Every answer, and one stated order', 'each value names who said it')}${quiet('designed')}`),
		]),
	},

	context: {
		label: 'What minetl stands between',
		html: chain(4, [
			['Publishers', 'Geological surveys, mining agencies, data portals', 'each serves its own way'],
			['minetl', 'One Python program that runs and exits', 'fetches, keeps, decodes, unifies, publishes'],
			['Repository', 'Open files: source tables and unified tables', 'the only memory'],
			['Readers', 'Applications, SQL, notebooks', 'no account, no server of ours'],
		]),
	},

	layers: {
		label: 'Two layers, each made from the one below',
		html: `<div class="stack">${card('to', 'Unify', 'designed, being built', `${seq(['Map to one vocabulary', 'Match records of one site', 'Choose a value, keep the others'])}<small>Its rule: every value says which source it came from.</small>`)}<p class="up">made from, and can be made again</p>${card(
			'from', 'Source', 'built',
			`${seq(['Fetch', 'Keep as served', 'Decode into the publisher’s columns'])}<small>Its rule: nothing the publisher said is changed.</small>`,
		)}<p class="up">fetched from</p>${card('dashed', 'Publishers', 'not ours', `<p class="cloud">${[own('ArcGIS REST'), own('WFS'), own('OGC API Features'), own('CKAN'), own('STAC'), own('files')].join('')}</p>`)}</div>${KEY}`,
	},

	pipeline: {
		label: 'One source, from its catalogue entry to the public dataset',
		html: flow(4, [
			['Catalogue', 'An entry names the address, the connector, its options and the licence.'],
			['Ask', 'A small request: has it changed? If reliably not, the run stops here.'],
			['Fetch', 'Each page or file, through one client that waits its turn.'],
			['Check', 'Short, or far smaller than last time? The last good copy stays.'],
			['Store', 'Each body as served, under its SHA-256. Added, never rewritten.', 'to'],
			['Record', 'A snapshot lists every page or file. It is written last.'],
			['Decode', 'Tables in the publisher’s columns, from the stored bytes, with no request.'],
			['Publish', 'Raw files, then tables, then snapshots.', 'to'],
		]),
	},

	quality: {
		label: 'What a change passes before it is trusted',
		html: flow(5, [
			['Requirement', 'A scenario says when the promise is kept.'],
			['Test', 'The production path, on a publisher’s recorded answers.'],
			['Gate', 'Fast tests, types and lint, on the exact merge.'],
			['Check', 'One small live request to a real publisher.'],
			['Verify', 'The published bytes, compared with ours.', 'to'],
		]),
	},

	path: {
		label: 'Writing and reading meet only in the repository',
		html: `<div class="stack">${card('', 'Writing', 'when a run is due', seq(['Publisher', 'Source', 'Unify', shared('repository')]))}${card('', 'Reading', 'whenever someone asks', seq(['Application', 'its own cache', shared('repository')]))}</div><p class="verdict">${good('no wait')}<span>A read answers at once. Where a rule allows it, it leaves one request for the next run.</span></p>`,
	},

	modes: {
		label: 'What an entry says, and how its source is loaded',
		html: pairs(['The entry says', 'The source is'], [
			pair(set('not_filled: …'), '', say('Not read', 'listed, with the reason'), 'off'),
			pair(set('storage: never'), '', say('Read on demand', 'nothing is stored')),
			pair(set('storage: reference'), '', say('Listed', 'the address, size and version of each item')),
			pair(`<span><code>storage: keep</code><small>one table</small></span>`, '', say('Taken whole', 'all of it, or nothing')),
			pair(`<span><code>storage: keep</code><small>many files</small></span>`, '', say('Backfilled', 'a slice each run, until none is left')),
		]),
	},

	backfill: {
		label: 'A backfill has no queue: each run works out what is left',
		html: flow(4, [
			['Wanted', 'What the policy asks for: report files within 5 km of a site with a depth.'],
			['Held', 'The files already in the store.'],
			['Left', 'The difference, nearest first.', 'to'],
			['Slice', 'Up to 45 minutes of it. The next run starts again at step 1.', 'dashed'],
		]),
	},

	upward: {
		label: 'A change travels only as far as it matters',
		html: chain(5, [['Bytes', 'one page changed'], ['Table', 'its table'], ['Statements', 'what its records say'], ['Sites', 'all of them today; by area is designed'], ['Files', 'theirs, in the repository']]),
	},

	changes: {
		label: 'Is a small answer enough to skip a fetch?',
		html: `${pairs(['The publisher gives', 'Then'], [
			pair(say('A strong marker, unchanged', 'the date a layer was edited, the hash of a listing'), '', `${say('Nothing is fetched', 'while the entry still asks for the same thing')}${good('skip')}`),
			pair(say('A weak marker', 'a count of rows, a list of addresses'), '', say('Fetched', 'a row can change and the count stay the same')),
			pair(say('A validator for one file', 'an <code>ETag</code>'), '', `${say('The server is asked', 'and answers that nothing changed')}${good('skip')}`),
			pair(say('Nothing'), '', say('Fetched', 'each time it is due')),
		])}<p class="verdict">${good('same bytes')}<span>A fetch that brings the bytes it brought before makes no new snapshot.</span></p>`,
	},

	refusals: {
		label: 'A refusal is met with the same steps, in the same order',
		html: flow(4, [
			['Plain', 'A plain request that says it is minetl.'],
			['Official', 'Another official address, where the publisher lists one.'],
			['Browser', 'An ordinary headless browser, in which the site’s own check runs.'],
			['Refused', 'Left for this run, and tried less and less often.', 'dashed'],
		]),
	},

	publication: {
		label: 'What decides whether a source is published',
		html: pairs(['The publisher’s terms', 'The source is'], [
			pair(say('State a licence'), '', `${say('Published', 'with credit and the licence')}${good('open')}`),
			pair(say('State none'), '', `${say('Published', 'with credit, and marked “not stated”')}${good('open')}`),
			pair(say('Forbid passing it on'), '', say('Kept on our machine', 'only the record of the fetch is public')),
			pair(say('Change, or the publisher objects'), '', say('Held, or taken down', 'by one command')),
		]),
	},

	partitions: {
		label: 'What decides the split, and what a change then sends',
		html: pairs(['What is stored', 'How it is split'], [
			pair(say('Raw files'), '', say('Packs of up to 64 MiB', 'a larger body is a file of its own')),
			pair(say('A register', 'fetched whole'), '', say('One file for each table', 'replaced when it changes')),
			pair(say('A backfill', 'taken in slices'), '', say('A part for each batch', 'added, never replaced')),
			pair(say('Unified statements'), '', say('One file for each source', 'one register changes, one file is sent')),
			pair(say('Unified sites'), '', say('One file for each area', 'draft: today it is one file'), 'off'),
		]),
	},

	order: {
		label: 'What is sent, in an order that is safe to stop at any point',
		html: flow(5, [
			['Raw', 'The bodies as served. Added, never replaced.'],
			['Tables', 'A changed table is replaced whole.'],
			['Snapshots', 'They name what is now there, so they go after it.'],
			['Cards', 'One for each source, written from the files.'],
			['Unified', 'The unified tables, in one commit.', 'to'],
		]),
	},

	datasets: {
		label: 'Two datasets, one for each layer',
		html: cols(2, [
			card('from', 'minetl-source', 'what one publisher says', list(['<code>raw/</code> the very bytes served', '<code>snapshots/</code> the record of each fetch', '<code>tables/</code> rows in the publisher’s columns, ready to query'])),
			card('to', 'minetl-facets', 'one record a site', list(['<code>site</code> the chosen value of each attribute', '<code>statement</code> what every source says', '<code>catalog_*</code> sources, tables and columns, as data', '<code>run</code> the history of every fetch'])),
		]),
	},

	plugin: {
		label: 'What a connector’s author writes, and what comes with it',
		html: `<div class="join">${card('from', 'You write', 'one class', facts([['<code>Options</code>', 'its settings'], ['<code>units</code>', 'what there is to fetch'], ['<code>parse</code>', 'answers into tables']]))}${wire('runs inside')}${card('to', 'You are given', 'for every connector', list(['Requests, pauses, retries, refusals', 'Storing, resuming, checks and holds', 'Publishing, cards and status']))}</div>`,
	},

	shapes: {
		label: 'Three shapes of connector, chosen by how the server answers',
		html: pairs(['The server answers', 'Build on'], [
			pair(say('A page at a time'), '', `<span><code>Paged</code><small>units, after, parse</small></span>`),
			pair(say('All in one'), '', `<span><code>Kind</code><small>units, parse</small></span>`),
			pair(say('With many files'), '', `<span><code>Collection</code><small>inputs, units, parse</small></span>`),
		]),
	},

	building: {
		label: 'How the unify layer is built, and what a change redoes',
		html: flow(5, [
			['Map', 'One source table at a time, into statements.'],
			['Match', 'By key, then by place and name, area by area.'],
			['Join', 'All pairs, once, into sites.'],
			['Choose', 'One value for each property, one area at a time.'],
			['Publish', 'All of a run’s files, or none.', 'to'],
		]),
	},

	serving: {
		label: 'One request, from the cache down to the repository',
		html: flow(5, [
			['Ask', 'An application asks for one site by its id.'],
			['Cache', 'Asked before, at this commit? The answer is given at once.'],
			['Commit', 'Which commit is the newest? Asked at most every five minutes.'],
			['Shard', 'One small file, named by a hash of the id. Read from the repository, then kept.'],
			['Answer', 'The site’s line, with what the caller accepts, its publishers and its commit.', 'to'],
		]),
	},

	answer: {
		label: 'A question, and an answer that says where each value came from',
		html: `<div class="join">${card('from', 'You ask', 'one site', facts([['id', '<code>…au_qld_minocc/493659</code>'], ['origin', 'any'], ['confidence', 'any']]))}${wire('find, filter, credit')}${card(
			'to', 'Mary Kathleen', 'one answer',
			facts([
				[shared('depth_m'), `230${said('Queensland, read from its text')}`],
				[shared('status'), `ABANDONED${said('Queensland', 'CLOSED')}`],
				[shared('ore_tonnes'), `${quiet('missing')} <code>not_asked</code>`],
				['credit', 'State of Queensland and Geoscience Australia, CC-BY-4.0'],
				['commit', '<code>9f2c41d</code>'],
			]),
		)}</div>`,
	},

	asking: {
		label: 'A read answers at once, and may leave a request',
		html: `${flow(5, [
			['Read', 'The answer comes at once: <code>not_asked</code>.'],
			['Request', 'Where a rule allows it, the read leaves one row. The same value again adds none.'],
			['Rule', 'At the next run, the rule decides, inside its budget.', 'dashed'],
			['Fill', 'Anything above 0 only for a request that carries a grant, inside its budget.'],
			['Read', 'The same address now has the value, or says why not.', 'to'],
		])}<p class="verdict">${good('never')}<span>No read waits, and no read does work. Only a rule spends.</span></p>`,
	},

	roadmap: {
		label: 'Where minetl stands',
		html: cols(3, [
			card('to', 'Works today', 'built', list(['The source layer: fetch, keep as served, decode', 'A connector for each protocol, and a catalogue of settings', 'Runs that resume, check and publish', 'Two public datasets, with a card for each source'])),
			card('model', 'Being built', 'designed', list(['The unify layer: vocabulary, mapping, matching, choice', 'A repository in a folder or an S3 bucket'])),
			card('dashed', 'Next', 'not started', list(['The loop that keeps mappings up to date', 'Values read from reports, with the quote', 'Rules that fill gaps inside a budget', 'An API over the unified tables', 'Scheduled runs'])),
		]),
	},

	versus: {
		label: 'To run it, to own it, to pay for it',
		html: grid(['minetl', 'Airflow + dbt', 'Airbyte', 'Fivetran + Snowflake'], [
			['Run', [
				['Deployment', '*any machine', to('https://airflow.apache.org/docs/apache-airflow/stable/administration-and-deployment/production-deployment.html', 'self-hosted'), to('https://docs.airbyte.com/platform/deploying-airbyte', 'self-hosted'), to('https://fivetran.com/docs/deployment-models', 'SaaS')],
				['Setup', '*three commands', to('https://airflow.apache.org/docs/helm-chart/stable/index.html', 'Helm chart'), to('https://docs.airbyte.com/platform/using-airbyte/getting-started/oss-quickstart', 'up to 30 min'), '*sign-up'],
				['Services always on', '*0', to('https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/overview.html', '4'), to('https://docs.airbyte.com/platform/understanding-airbyte/high-level-view', '6 or more'), '*0'],
				['Memory', '6.1 GB at peak', to('https://airflow.apache.org/docs/apache-airflow/stable/howto/docker-compose/index.html', '4 GB for a trial'), to('https://docs.airbyte.com/platform/using-airbyte/getting-started/oss-quickstart', '8 GB or more'), '*none'],
				['Kubernetes', '*no', to('https://airflow.apache.org/docs/apache-airflow/stable/howto/docker-compose/index.html', 'advised'), to('https://docs.airbyte.com/platform/using-airbyte/getting-started/oss-quickstart', 'yes'), '*no'],
				['Scale-out', 'planned', to('https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/executor/index.html', 'workers'), to('https://docs.airbyte.com/platform/operator-guides/scaling-airbyte', 'cluster'), 'vendor’s'],
				['Federation', 'planned', to('https://airflow.apache.org/docs/apache-airflow-providers-edge3/stable/index.html', 'edge workers'), to('https://docs.airbyte.com/platform/hybrid-deployment', 'paid plan'), to('https://fivetran.com/docs/core-concepts/deployment-models/hybrid-deployment', 'paid plan')],
			]],
			['Own', [
				['Staff, in-house (our estimate)', '*≈ 0.1 FTE', '≈ 0.5–1 FTE', '≈ 0.3–0.5 FTE', '≈ 0.1–0.3 FTE'],
				['Staff, outsourced', 'none', 'optional', 'optional', 'included'],
				['Day-2 operations', '*run it again', to('https://airflow.apache.org/docs/apache-airflow/stable/installation/upgrading.html', 'database, upgrades'), to('https://docs.airbyte.com/platform/operator-guides/upgrading-airbyte', 'cluster, upgrades'), 'vendor’s'],
				['Warehouse', '*not needed', 'needed', 'needed', 'Snowflake'],
				['Licence', 'MIT', to('https://github.com/apache/airflow/blob/main/LICENSE', 'Apache 2.0'), to('https://docs.airbyte.com/platform/developer-guides/licenses', 'ELv2'), 'commercial'],
			]],
			['Pay', [
				['Metered', '*nothing', 'nothing', 'nothing', `${to('https://fivetran.com/docs/usage-based-pricing', 'rows')}, ${to('https://docs.snowflake.com/en/user-guide/cost-understanding-overall', 'compute, storage')}`],
				['Grows with', '*work done', 'hours up', 'hours up', 'rows, queries'],
				['TCO a month', 'run hours × machine, staff', '730 h × servers, warehouse, staff', '730 h × cluster, warehouse, staff', 'rows, compute, storage, staff'],
			]],
		]),
	},

	errata: {
		label: 'A source, its shadow, and the two laid together',
		html: `<div class="join">${`<div class="stack">${card('from', 'au_qld_minocc', 'the publisher’s, never changed', facts([['site', 'ALBION'], [own('work_extent'), '115M LONG X 15M WIDE X 2015M DEEP']]))}${card('dashed', 'au_qld_minocc_errata', 'its shadow, ours', facts([['says', '<code>clear</code> the depth: it is wrong, and the right one is not known'], ['because', 'nearly twice the next deepest, at a site 115 m long'], ['holds while', 'the row says 2015M'], ['by', 'a named person']]))}</div>`}${wire('map a copy')}${card(
			'to', 'Statement', 'in the unify layer', facts([[shared('depth_m'), 'none, and why'], [shared('length_m'), '115'], ['also said', '2015, by the publisher']]),
		)}</div><p class="verdict">${quiet('designed')}<span>The record is real, and nobody has corrected it yet. If the publisher changes the row, the correction no longer fits and is not used.</span></p>`,
	},

	ripple: {
		label: 'How far one change travels',
		html: tabs('ripple', [
			['A depth is corrected', ripple([['1 of 12 pages', 'on'], ['1 table', 'on'], ['1 source', 'on'], ['not needed', ''], ['1 map area', 'on'], ['1 commit', 'on']]), 'No name, position or key changed, so matching is skipped. Only sites in that map area (a country, or a cell of a grid in one) are chosen again.'],
			['Rows are reordered', ripple([['12 of 12 pages', 'on'], ['1 table', 'on'], ['the same', 'stop'], ['not needed', ''], ['not needed', ''], ['source only', 'on']]), 'Every page differs, and what they say does not. The change stops at the statements.'],
			['A column is understood', ripple([['none', ''], ['none', ''], ['1 source', 'on'], ['not needed', ''], ['areas it covers', 'on'], ['1 commit', 'on']]), 'The bytes are the same and their meaning is new. No publisher is asked again.'],
			['Nothing changed', ripple([['same bytes', 'stop'], ['not needed', ''], ['not needed', ''], ['not needed', ''], ['not needed', ''], ['none', '']]), 'This register gives no date that can be trusted, so its pages are fetched and found to be the same. Where there is such a date, a small request or two is enough.'],
		]),
	},

	gallery: {
		label: 'Examples',
		html: gallery([
			['Find', 'Start from a place, a word or a number.', [
				['nearest', 'Find the mines near a point, with no spatial database.', ['Parquet', 'DuckDB', 'list'], `<svg viewBox="0 0 200 104" aria-hidden="true"><circle class="ring" cx="100" cy="52" r="46"/><circle class="ring" cx="100" cy="52" r="24"/><path class="grey" d="M128 40h0M66 72h0M141 71h0M82 14h0M34 46h0M170 30h0M20 90h0M181 86h0M52 20h0"/><path class="pen" d="M100 52h0"/></svg>`],
				['search', 'Search the text of scanned reports, and get the page to open.', ['reports', 'text', 'page'], `<div class="mini"><span class="box">Mary Kathleen open cut</span><span><b>cr043570</b>, page 2</span><small>…4 kilometers North West of the <mark>Mary Kathleen open cut</mark>…</small></div>`],
				['trace', 'Follow a number back to the bytes a server sent, and check their hash.', ['site', 'statement', 'raw bytes'], `<div class="mini"><span>${shared('depth_m')} <b>230</b></span><i>↓</i><span>${own('work_extent')} … X 230M DEEP</span><i>↓</i><span><code>sha256 6794ba34…</code> ${good('✓')}</span></div>`],
			]],
			['Compare', 'See what the registers say, and what they leave out.', [
				['registers', 'See what each of 14 registers fills in, before comparing two of them.', ['site', 'group', 'table'], `<div class="mini wide"><span><small>depth, by register</small></span>${[['QLD', 48], ['VIC', 15], ['WA', 0]].map(([n, a]) => `<span class="gauge"><small>${n}</small><u><i style="width:${a}%"></i></u></span>`).join('')}</div>`],
				['copper', 'Count one metal in the registers of six countries, each in its own words.', ['6 registers', '6 words', 'count'], `<div class="mini"><span>${own('ressursUndertype')} kobber</span><span>${own('SUBSTANCIAS')} cobre</span><span>${own('main_commodity')} copper</span></div>`],
				['disagree', 'List the mines where official records name different commodities.', ['conflicts', 'join', 'list'], `<div class="mini"><b>MARY KATHLEEN</b><span>${own('minocc')} rare earths</span><span>${own('minocc_db')} uranium</span></div>`],
			]],
			['Use', 'Check it, take it somewhere else, and give credit.', [
				['gaps', 'See how complete each property is, and who gave it.', ['Parquet', 'count', 'chart'], `<div class="mini wide">${[['name', 84, 0], ['status', 67, 0], ['commodity', 18, 0], ['depth', 2, 7]].map(([n, a, b]) => `<span class="gauge"><small>${n}</small><u><i style="width:${a}%"></i><i class="alt" style="width:${b}%"></i></u></span>`).join('')}</div>`],
				['export', 'One commodity as GeoJSON, for QGIS or a web map.', ['Parquet', 'DuckDB', 'GeoJSON'], dots()],
				['cite', 'List whom to credit for the sites on your map, and under which licence.', ['box', 'registers', 'credits'], `<div class="mini"><span>© State of Queensland</span><span>© Geoscience Australia</span><small>CC-BY-4.0</small></div>`],
			]],
			['Run', 'minetl itself, on your own computer.', [
				['sync', 'Run three times, and see that only what changed is fetched and made again.', ['server', 'minetl', 'tables'], `<div class="mini runs"><span><small>first</small>${squares(3, 3)}</span><span><small>same</small>${squares(3, 0)}</span><span><small>1 row</small>${squares(3, 1)}</span></div>`],
				['../catalogue', 'Add a publisher with a few lines of settings, and no code.', ['address', 'settings', 'table'], '<div class="mini code"><code>xx_example_register:</code><code>&nbsp; kind: <b>arcgis</b></code><code>&nbsp; url: https://…/MapServer/12</code><code>&nbsp; cadence: weekly</code></div>', 'Catalogue'],
				['../plugins', 'Write a connector for a protocol that is not read yet. Three complete ones to start from.', ['protocol', 'Python', 'tables'], '<div class="mini code"><code><b>@connector</b>("example_pages")</code><code>class ExamplePages(Paged):</code><code>&nbsp; def units(self, get): …</code><code>&nbsp; def parse(self, bodies): …</code></div>', 'Plugins'],
			]],
		]),
	},

	nearest: {
		label: 'From a public file to the eight nearest sites',
		html: `<div class="io">${card('', 'site', 'on Hugging Face', '<p>142,061 rows in one Parquet file</p>')}${wire('box, then sort')}${card('to', 'Nearest to 140.01, −20.75', '', facts([['0.0 km', 'MARY KATHLEEN'], ['1.7 km', 'LORD PETER'], ['2.1 km', 'KOPPANY'], ['3.0 km', 'RITA']]))}</div>`,
	},

	trace: {
		label: 'Four steps down, from a value to the bytes',
		html: chain(4, [
			['Value', `${shared('depth_m')} <b>230</b>`, 'site: Mary Kathleen'],
			['Statement', '<code>derived</code>', 'by the rule dimensions_v1'],
			['Row', '“… X 230M DEEP”', 'au_qld_minocc, row 13676'],
			['Bytes', '<code>6794ba34…</code>', 'sha256, the same today'],
		]),
	},

	disagree: {
		label: 'The same mines, in two datasets of one department',
		html: pairs(['Map service', 'Database'], [
			pair(`${own('MARY KATHLEEN')} rare earths`, 'or', 'uranium'),
			pair(`${own('MOUNT WYATT')} gold`, 'or', 'copper'),
			pair(`${own('GRANTS GULLY')} lithium`, 'or', 'gold'),
		]),
	},

	search: {
		label: 'From a phrase to a page',
		html: `<div class="io">${card('', 'Search', '32,894 passages', '<p><span class="box">Mary Kathleen open cut</span></p>')}${wire('text')}${card('to', 'cr043570, page 2', 'a report of 2006', '<p>“…located 4 kilometers North West of the <mark>Mary Kathleen open cut</mark>. It joins the tailings dam of this former uranium mine.”</p>')}</div>`,
	},

	gaps: {
		label: 'Share of 142,061 sites that have each property',
		html: `<div class="gauges">${[['site_kind', 99.9, 0], ['name', 84.3, 0], ['status', 67.2, 0], ['primary_commodity_code', 18.2, 0], ['depth_m', 2, 7.3], ['length_m', 0.6, 7.1]].map(([n, a, b]) => `<span class="gauge"><code>${n}</code><u><i style="width:${a}%"></i><i class="alt" style="width:${b}%"></i></u><b>${Math.round(a + b)}%</b></span>`).join('')}</div><p class="legend"><span><i></i>stated by a publisher</span><span><i class="alt"></i>worked out by a rule</span></p>`,
	},

	export: {
		label: 'Sites where a register names uranium, among all sites',
		html: `${dots()}<p class="legend"><span><i class="dot"></i>1,588 sites with uranium</span><span><i class="dot grey"></i>where any site is recorded</span></p>`,
	},

	registers: {
		label: 'Share of each register’s sites that have a depth',
		html: `<div class="gauges">${[['au_qld_minocc', 48], ['au_vic_minsite', 15], ['au_nat_mineview', 9], ['au_nat_occurrences', 4], ['au_wa_minedex', 0], ['au_nsw_minocc', 0]].map(([n, a]) => `<span class="gauge"><code>${n}</code><u><i style="width:${a}%"></i></u><b>${a}%</b></span>`).join('')}</div>`,
	},

	copper: {
		label: 'Copper, as six countries write it',
		html: pairs(['The register’s own column', 'Its word'], [
			['Brazil', 'SUBSTANCIAS', 'cobre'], ['Chile', 'RECURSO', 'cobre'], ['Greenland', 'main_commodity', 'copper'],
			['Norway', 'ressursUndertype', 'kobber'], ['Spain', 'Sustancia', 'cobre'], ['Australia', 'commodity', 'copper'],
		].map(([land, column, word]) => pair(`${land} ${own(column)}`, '=', word))),
	},

	cite: {
		label: 'From the sites on a map to the credits under it',
		html: `<div class="io">${card('', 'A box', '139.5 to 140.5 east', '<p>the country around Mary Kathleen</p>')}${wire('their registers')}${card('to', 'Credits', '', list(['© State of Queensland 2026, CC-BY-4.0', 'Copyright Commonwealth of Australia 2022, CC-BY-4.0']))}</div>`,
	},

	source: {
		label: 'What the source layer does with one publisher',
		html: chain(4, [
			['Pull', 'Is it due? Has it changed?', 'only then is it fetched'],
			['Read', 'Asked page by page, with pauses', 'by the connector for its protocol'],
			['Write', 'Kept as served, then decoded', 'each response under its hash'],
			['Publish', 'Checked, and in one commit', 'or the last good copy stays'],
		]),
	},

	unifying: {
		label: 'From many tables to one',
		html: chain(5, [
			['Read', 'What is in the column?', `${own('work_extent')}`],
			['Map', 'What does it mean?', `${shared('depth_m')}`],
			['Match', 'Which records are one site?', '5 records, 1 mine'],
			['Polyfill', 'What fills the gap?', 'a report, a model'],
			['Write', 'Which value is shown?', '230, and who said it'],
		]),
	},

	stored: {
		label: 'What is kept of one fetch, and what is made from it',
		html: chain(4, [
			['Source', '<code>au_qld_minocc</code>', 'its entry: address, licence'],
			['Snapshot', 'one fetch, on 22 December', 'lists its 12 pages, with their hashes'],
			['Bodies', '12 responses, as served', 'each named by its SHA-256'],
			['Table', '21,380 rows', 'decoded from the bodies'],
		]),
	},

	sync: {
		label: 'Three registers, and what each run downloads',
		html: `<div class="cols n3">${[['First load', 3, '3 downloads, 3 tables'], ['Nothing changed', 0, 'no download, no table'], ['One row changed', 1, '1 download, 1 table']].map(([title, n, what]) => card(n ? 'to' : '', title, '', `<div class="runs">${squares(3, n)}</div><p>${what}</p>`)).join('')}</div>`,
	},
};

/** The figure of that name, on one line: Markdown ends HTML at an empty one. */
export function figure(name) {
	const found = FIGURES[name];
	if (!found) throw new Error(`no figure is called "${name}": see site/scripts/figures.mjs`);
	return `<figure class="fig fig-${name} not-content" aria-label="${found.label}"><figcaption>${found.label}</figcaption>${keyed(found.html).replace(/\s*\n\s*/g, '')}</figure>`;
}
