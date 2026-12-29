// The guide's own figures: worked examples built from a few parts (a chip, a card, a wire), as HTML that takes its colours from
// the page (src/styles/figures.css). A page shows one with a line `<!-- figure: mapping -->`. One colour has one meaning in all of
// them: blue is a publisher's own word, yellow is the shared vocabulary, violet is an AI model.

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
const KEY = `<p class="key">${own('publisher’s word')}${shared('shared vocabulary')}${ai('AI model')}</p>`;

const SURVEY = [[own('OCC_NAME'), 'OAK HILL'], [own('STATUS'), 'ABANDONED MINE'], [own('DEPTH_FT'), '120']];
const REGISTER = [[own('title'), 'Oak Hill Mine'], [own('state'), 'closed'], [own('max_depth_m'), '45']];
const said = (by, more) => `<small class="said">${by}${more ? ` · also said: ${more}` : ''}</small>`;

/** One row of the mapping: a column, what is done, what it means. */
const mapped = (column, value, does, means, result) =>
	`<div class="row"><span>${own(column)}<code>${value}</code></span>${wire(does)}<span>${means}<code>${result}</code></span></div>`;

const step = (n, title, kind, body) => `<li class="card ${kind}">${head(title, n)}${body}</li>`;

export const FIGURES = {
	unify: {
		label: 'Two records of one mine become one site',
		html: `<div class="join"><div class="stack">${card('from', 'Geological survey', 'record 4417', facts(SURVEY))}${card('from', 'Mines register', 'record M-0093', facts(REGISTER))}</div>${wire('map, match, choose')}${card(
			'to', 'Oak Hill Mine', 'one site',
			facts([
				[shared('name'), `Oak Hill Mine${said('register', 'OAK HILL')}`],
				[shared('status'), `CLOSED${said('register', 'ABANDONED')}`],
				[shared('depth_m'), `45${said('register', '36.6')}`],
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
		label: 'Six columns of one table, and what each means',
		html: `<div class="rows"><div class="row top"><span>Column and value</span><span></span><span>Meaning and value</span></div>${[
			mapped('OCC_NAME', 'OAK HILL', 'as written', shared('name'), 'OAK HILL'),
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
		html: `<div class="match">${card('from', 'OAK HILL', 'survey 4417', '')}<div class="near"><svg viewBox="0 0 200 84" aria-hidden="true"><circle cx="100" cy="42" r="38" class="ring"/><path d="M80 46 120 38" class="line"/><circle cx="80" cy="46" r="5" class="a"/><circle cx="120" cy="38" r="5" class="b"/></svg><b>40 m apart</b></div>${card('from', 'Oak Hill Mine', 'register M-0093', '')}</div><ul class="proof"><li>${good('✓')} within the distance set for mines</li><li>${good('✓')} names agree: <code>oak hill</code> = <code>oak hill</code> <s>mine</s></li><li>${quiet('–')} no shared number to go by</li></ul><p class="verdict">${shared('same site')}<span>confidence 0.9, with its evidence</span></p><div class="apart">${card('from', 'Oak Hill Gold Mine', '35 m away', '')}<ul class="proof"><li>${good('✓')} within the distance</li><li>${bad('✕')} names differ: <code>oak hill <u>gold</u></code>. What was mined is part of a name</li><li>${quiet('kept apart')} and the reason is kept too</li></ul></div>`,
	},

	choice: {
		label: 'Which depth is shown, and why',
		html: `<ol class="ranks">${[
			['1', 'A person’s correction', quiet('none'), ''],
			['2', 'Publishers’ own columns', `<b class="won">45 m</b> <small>register</small> <code>36.6 m</code> <small>survey</small>`, `the largest wins: ${shared('depth_m')} says so`, 'win'],
			['3', 'Read from a publisher’s text', `<code>about 40 m</code> <small>report, page 12</small>`, 'kept, not shown'],
			['4', 'Inferred by a model', quiet('not asked'), 'no need'],
		].map(([n, who, what, why, kind = '']) => `<li class="${kind}"><i>${n}</i><b>${who}</b><span>${what}</span><small>${why}</small></li>`).join('')}</ol>`,
	},

	document: {
		label: 'A line on a page becomes a value with its evidence',
		html: `<div class="join"><div class="page" aria-hidden="true"><small>page 12</small><i></i><i></i><i class="s"></i><mark>No. 2 shaft was sunk to a depth of 45 m</mark><i></i><i></i><i class="s"></i><i></i></div>${wire('read')}${card(
			'model', 'No. 2 shaft', 'a statement',
			facts([[shared('depth_m'), '45'], ['quote', '“sunk to a depth of 45 m”'], ['where', 'page 12, and the box on it'], ['read by', `${ai('model')} or OCR, by name and version`], ['file', '<code>sha256 9f2c…</code>']]),
		)}</div>`,
	},

	polyfill: {
		label: 'A missing depth, looked for in the cheapest place first',
		html: `<p class="ask">${shared('depth_m')} <span>is missing for Oak Hill</span></p><ol class="stairs">${[
			['A remark we already hold', 'free', '“old workings, flooded”', quiet('nothing'), ''],
			['A report’s own text', 'a request', 'the PDF is a scan: no text in it', quiet('nothing'), ''],
			['OCR of the scan', 'computer time', '“sunk to a depth of 45 m”', good('found'), 'win'],
			['An AI model', 'money', 'shown only the pages still unclear', quiet('not needed'), 'off'],
		].map(([what, cost, saw, end, kind]) => `<li class="card ${kind}">${head(what)}<span class="cost">${cost}</span><p>${saw}</p>${end}</li>`).join('')}</ol><p class="verdict">${shared('depth_m')} <b>45</b><span>origin: read from a report, page 12</span></p>`,
	},

	sync: {
		label: 'A table of 40 pages, in a week when one row changed',
		html: `<div class="counts">${[
			[40, 'pages asked for', 1], [1, 'page stored', 1], [1, 'table made again', 1], [1, 'file sent', 1],
		].map(([n, what]) => `<div><span class="dots">${Array.from({ length: n }, (_, i) => `<i${n === 1 || i === 16 ? ' class="on"' : ''}></i>`).join('')}</span><b>${n}</b><small>${what}</small></div>`).join(wire())}</div><p class="apart">${good('no change')}<span>In a week when nothing changed: <b>one small request</b>, and nothing after it.</span></p>`,
	},

	cost: {
		label: 'What a rule would cost, worked out before it starts',
		html: `<div class="bars">${[
			['Reports about 25 mines', 100, '140', ''],
			['less those already read', 36, '50 left', ''],
			['less the same file listed twice', 30, '42 left: 42 requests', ''],
			['text inside: read directly', 21, '30', 'good'],
			['scans: OCR, 40 minutes', 9, '12', 'good'],
			['still unclear: 60 pages to a model', 5, '$0.12', 'model'],
		].map(([what, share, label, kind]) => `<span>${what}</span>${bar(share, label, kind)}`).join('')}</div><p class="verdict">${good('within the limit')}<span>of 5 US dollars a month, so it runs</span></p>`,
	},

	silence: {
		label: 'A server that leaves rows out and says nothing',
		html: `<div class="split"><div>${bar(87, 'asked for 1,000 rows, got 870, and no error', 'warn')}</div><div>${bar(100, '500 of 500', 'good')}${bar(74, '370 of 500', 'warn')}</div><div>${bar(100, '250', 'good')}${bar(100, '250', 'good')}${bar(100, '250', 'good')}${bar(48, '120 of 250', 'warn')}</div></div><p class="verdict">${good('found')}<span>the rows that do not come are counted and named, and the last good table stays</span></p>`,
	},

	trace: {
		label: 'From a value on a map back to the bytes that said it',
		html: `<ol class="chain">${[
			['Value', shared('depth_m'), '45'],
			['Statement', 'register M-0093', 'says 45'],
			['Mapping', own('max_depth_m'), 'is depth_m, in metres'],
			['Record', 'row of the table', 'as decoded'],
			['Bytes', '<code>sha256 9f2c…</code>', 'as served, 10 December'],
			['Publisher', 'Mines register', 'and its licence'],
		].map(([what, a, b]) => `<li class="card">${head(what)}<p>${a}</p><small>${b}</small></li>`).join('')}</ol>`,
	},
};

/** The figure of that name, on one line: Markdown ends HTML at an empty one. */
export function figure(name) {
	const found = FIGURES[name];
	if (!found) throw new Error(`no figure is called "${name}": see site/scripts/figures.mjs`);
	return `<figure class="fig fig-${name} not-content" aria-label="${found.label}"><figcaption>${found.label}</figcaption>${found.html.replace(/\s*\n\s*/g, '')}</figure>`;
}
