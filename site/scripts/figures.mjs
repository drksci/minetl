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
const KEY = '<p class="key"></p>';
/** The key, with the colours that the figure uses and no other. */
const keyed = (html) => {
	const used = [['own', own('publisher’s word')], ['shared', shared('shared vocabulary')], ['ai', ai('AI model')]].filter(([kind]) => html.includes(`"chip ${kind}"`));
	return html.replace(KEY, used.length > 1 ? `<p class="key">${used.map(([, chip]) => chip).join('')}</p>` : '');
};

const SURVEY = [[own('OCC_NAME'), 'OAK HILL'], [own('STATUS'), 'ABANDONED MINE'], [own('DEPTH_FT'), '120']];
const REGISTER = [[own('title'), 'Oak Hill Mine'], [own('state'), 'closed'], [own('max_depth_m'), '45']];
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
		].map(([what, cost, saw, end, kind]) => `<li class="card ${kind}">${head(what)}<span class="cost">${cost}</span><p>${saw}</p>${end}</li>`).join('')}</ol><p class="verdict">${shared('depth_m')} <b>45</b><span>origin: derived · evidence: the report, page 12</span></p>`,
	},

	sync: {
		label: 'A table of 40 pages, in a week when one row changed',
		html: `<div class="counts">${[
			[40, 'pages asked for', 1], [1, 'page stored', 1], [1, 'table made again', 1], [1, 'file sent', 1],
		].map(([n, what]) => `<div><span class="dots">${Array.from({ length: n }, (_, i) => `<i${n === 1 || i === 16 ? ' class="on"' : ''}></i>`).join('')}</span><b>${n}</b><small>${what}</small></div>`).join(wire())}</div><p class="apart">${good('no change')}<span>In a week when nothing changed: <b>one small request</b>, and nothing after it.</span></p>`,
	},

	cost: {
		label: 'What a rule would use, estimated before it starts',
		html: `<div class="bars">${[
			['Reports about 25 mines', 100, '140', ''],
			['less those already read', 36, '50 left', ''],
			['less the same file listed twice', 30, '42 left: 42 requests', ''],
			['text inside: read directly', 21, '30', 'good'],
			['scans: OCR, 40 minutes', 9, '12', 'good'],
			['still unclear: a model reads 60 pages', 5, '90,000 tokens', 'model'],
		].map(([what, share, label, kind]) => `<span>${what}</span>${bar(share, label, kind)}`).join('')}</div><p class="verdict">${good('within budget')}<span>42 requests, 40 minutes and 90,000 tokens, so it runs</span></p>`,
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

	cascade: {
		label: 'One corrected depth, and how far it travels',
		html: `${flow(3, [
			['Bytes', '1 response of 12 differs, and is stored.', 'to'],
			['Table', 'That table is decoded again.', 'to'],
			['Statements', 'Those of that one source.', 'to'],
			['Match', 'Skipped: no name, position or key has changed.', 'off'],
			['Values', 'The sites of one map area. All others stay.', 'to'],
			['Publish', 'One commit, with everything that changed.', 'to'],
		])}<p class="verdict">${good('stops')}<span>where nothing differs, nothing after it runs</span></p>`,
	},

	demand: {
		label: 'What a reader wants decides what is worked out',
		html: `${flow(5, [
			['Ask', 'An application names the values it needs, and which origins it accepts.'],
			['Have', 'What is published comes back at once. Each gap says why it is empty.'],
			['Estimate', 'A dry run counts the gaps, and how much work filling them would be.', 'dashed'],
			['Grant', 'Metered work needs a signed token with a budget and an end date.', 'dashed'],
			['Fill', 'The next run takes the cheapest evidence that answers, and publishes it for everyone.', 'dashed'],
		])}<p class="verdict">${quiet('designed')}<span>The dashed steps are not built yet.</span></p>`,
	},

	difference: {
		label: 'Five choices that are usually made the other way',
		html: pairs(['Usually', 'In minetl'], [
			pair(say('A script for each source', 'it breaks when the server changes', 'was'), '', `${say('A connector for each protocol', 'a new source is a few lines of settings')}${good('built')}`),
			pair(say('A cleaned copy', 'what the publisher sent is gone', 'was'), '', `${say('The bytes, exactly as served', 'every table can be made again, and checked')}${good('built')}`),
			pair(say('Load everything, or nothing', 'slow servers are asked again and again', 'was'), '', `${say('Only what changed', 'one small request, where the publisher dates its data')}${good('built')}`),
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
			['Ask', 'One small request: has it changed? If reliably not, the run stops here.'],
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

	ripple: {
		label: 'A change travels only as far as it matters',
		html: chain(5, [['Bytes', 'one page changed'], ['Table', 'its table'], ['Statements', 'what its records say'], ['Sites', 'those in its areas'], ['Files', 'theirs, in the repository']]),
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

	erratum: {
		label: 'A correction is a row in a public list, not an edit',
		html: flow(5, [
			['Find', 'A person finds a record that is wrong.'],
			['Draft', '<code>errata draft</code> fills in a row, with the publisher’s value of today.'],
			['Check', '<code>errata --file</code> says what would become of each row.'],
			['Publish', 'The list is committed to the dataset. The next run reads and reports it.', 'to'],
			['Apply', 'Draft: used where the unified tables are made. The source table never changes.', 'dashed'],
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
		html: `<div class="join">${card('from', 'You ask', 'one site', facts([['id', '<code>…site:xx_survey/4417</code>'], ['origin', 'any'], ['confidence', 'any']]))}${wire('find, filter, credit')}${card(
			'to', 'Oak Hill Mine', 'one answer',
			facts([
				[shared('depth_m'), `45${said('register', '36.6')}`],
				[shared('status'), `CLOSED${said('register', 'ABANDONED')}`],
				[shared('ore_tonnes'), `${quiet('missing')} <code>not_asked</code>`],
				['credit', 'Mines register, CC-BY-4.0 · Geological survey, licence not stated'],
				['commit', '<code>9f2c41d</code>'],
			]),
		)}</div>`,
	},

	asking: {
		label: 'A read answers at once, and may leave a request',
		html: `${flow(5, [
			['Read', 'The answer comes at once: <code>not_asked</code>.'],
			['Request', 'Where a rule allows it, the read leaves one row. The same value again adds none.'],
			['Rule', 'At the next run, the rule decides, inside its limit.', 'dashed'],
			['Fill', 'Metered work only for a request that carries a grant, inside its budget.'],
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
};

/** The figure of that name, on one line: Markdown ends HTML at an empty one. */
export function figure(name) {
	const found = FIGURES[name];
	if (!found) throw new Error(`no figure is called "${name}": see site/scripts/figures.mjs`);
	return `<figure class="fig fig-${name} not-content" aria-label="${found.label}"><figcaption>${found.label}</figcaption>${keyed(found.html).replace(/\s*\n\s*/g, '')}</figure>`;
}
