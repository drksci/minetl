// The guide's own figures. A page shows one with a line `<!-- figure: name -->`. The example of all of them is Acme County
// (stories.mjs); what they are made of is in parts.mjs.

import { BASE } from './pages.mjs';
import { own, shared, ai, good, bad, quiet, wire, card, facts, bar, KEY, keyed, said, step, say, pair, pairs, set, flow, chain, seq, list, cols, to, count, sum, tick, glance, tabs, ripple, line, timeline, STATED } from './parts.mjs';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { flood } from './flood.mjs';
import { book, scene, twins } from './scene.mjs';
import { PROVENANCE, ACCEPT, stage, grid, drawing, stories, story } from './stories.mjs';

const RIVERS = JSON.parse(readFileSync(join(process.cwd(), 'scripts/basins.json'), 'utf8'));
const MOST = Math.max(...RIVERS.basins.map(({ mines }) => mines));

const PRODUCTS = ['minetl', 'Airflow + dbt', 'Airbyte', 'Fivetran + Snowflake'];
/** Machines and people of one total, in thousands of dollars, on one scale for all. */
const split = (machines, people) => `<span class="made" aria-hidden="true"><i style="width:${(machines / 1.09).toFixed(1)}%"></i><i style="width:${(people / 1.09).toFixed(1)}%"></i></span>`;
const FLOOD = JSON.parse(readFileSync(join(process.cwd(), 'scripts/flood.json'), 'utf8'));
export const FIGURES = {
	twins: story('twins'),
	gap: story('gap'),
	typo: story('typo'),
	newcomer: {
		label: 'One file and one line make one more table',
		html: flow(4, [
			['File', '<code>police_<wbr>station.csv</code>'],
			['Line', '<code>"police_station": <wbr>"csv"</code>'],
			['Table', '<code>xx_police_<wbr>station</code>'],
			['Answer', 'joined with the Town Hall’s, by house number', 'end'],
		]),
	},
	stories: { label: 'Three stories, from the list to the answer', html: stories() },
	in_source: grid('What each story does here', ['pull', 'read', 'write', 'store', 'errata']),
	in_unify: grid('What each story does here', ['map', 'match', 'polyfill', 'ripple']),
	correction: drawing('A note beside the list', 'typo', 'errata'),
	mapping: drawing('Their words, and ours', 'twins', 'map'),
	pair: drawing('Two records, one house', 'twins', 'match'),
	change: drawing('One number changes', 'typo', 'ripple'),
	answer: drawing('Raven Hall, as it is answered', 'twins', 'api'),
	...Object.fromEntries(['pull', 'read', 'write', 'store', 'errata', 'map', 'match', 'polyfill', 'ripple', 'api'].map((key) => [`at_${key}`, stage(key)])),
	get fill() {
		return { label: 'How a gap is filled', html: scene() };
	},
	get book() {
		return { label: 'A table read out of a visitors’ book', html: book() };
	},
	accept: { label: 'One question, and three answers by what the caller accepts', html: tabs('accept', ACCEPT) },
	get unify() {
		return { label: 'Two lists in, one house out', html: twins() };
	},
	problem: {
		label: 'The haunted houses of Acme County, by three offices',
		html: `${cols(3, [
			card('from told', 'Town Hall', 'a spreadsheet', facts([[own('HOUSE_NM'), 'RAVEN HALL'], [own('GHOST_CT'), '<b>3</b>'], [own('HT_FT'), '30']])),
			card('from told', 'Tourist Board', 'a map', facts([[own('title'), 'Raven Hall (Haunted!)'], [own('about'), '“<b>13 ghosts</b>, best seen at midnight”']])),
			card('from told', 'Ghost Society', 'a box of letters', facts([[own('house'), 'The Old Mill'], [own('letter'), 'a scan of 1987']])),
		])}<p class="verdict"><b>How many ghosts?</b><span>At Raven Hall 3, or 13. At the Old Mill, it is in the letter.</span></p>`,
	},
	provenance: { label: 'Five ways a value is made', html: PROVENANCE },
	trace: {
		label: 'From a value back to the bytes that said it',
		html: chain(4, [['Value', `${shared('ghosts')} <b>3</b>`, 'house: Raven Hall'], ['Statement', STATED, 'by the Town Hall'], ['Row', '<code>1,RAVEN HALL,3,30</code>', 'row 1 of <code>town_hall</code>'], ['Bytes', '<code>4cef3028…</code>', 'sha256, the same today']]),
	},
	stored: {
		label: 'What is kept of one fetch, and what is made from it',
		html: chain(4, [['Source', '<code>town_hall</code>', 'its entry: address, licence'], ['Snapshot', 'Tuesday’s fetch', 'lists each answer, with its hash'], ['Bodies', '<code>4d45b2be…</code>', 'the bytes, as served'], ['Table', '3 houses', 'decoded from the bytes']]),
	},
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

	kinds: {
		label: 'Three kinds of thing, and how they relate',
		html: chain(3, [['document', 'a letter, a plan, a map', 'is about a house'], ['house', 'a place that may be haunted', 'has rooms'], ['room', 'the stairs, the attic', 'is part of a house']]),
	},


	vocabulary: {
		label: 'Four columns that mean one thing, and one that only looks like it',
		html: `<div class="join"><div class="cloud">${['GHOST_CT', 'n_ghosts', 'Geister', 'fantômes'].map((c) => `<span>${own(c)}</span>`).join('')}</div>${wire('same meaning')}${card(
			'to', shared('ghosts'), 'a property', `<p>How many ghosts live in a house.</p>${facts([['unit', 'a count'], ['if offices differ', 'the surer one'], ['known to', '4 columns']])}`,
		)}</div><div class="apart">${own('GHOST_TOURS')}<span>looks alike, and is kept apart: it counts the <b>tours</b>, not the ghosts</span></div>${KEY}`,
	},


	inference: {
		label: 'What does this column mean? The evidence, and the answer',
		html: `<div class="join">${card('from', own('Geister'), 'a German list', facts([
			['described as', '“Anzahl der Geister”'], ['commonest values', '1, 2, 7'], ['filled', '64% of rows'], ['column beside it', own('Haus')],
		]))}${wire('infer')}${card('model', 'The reasoning', 'kept with the answer', `${list([
			'<b>Geister</b> is German for ghosts', 'the description says “number of”', 'the values are small whole numbers', 'a second look, taken blind, agrees',
		])}<p>${ai('means')} ${shared('ghosts')}</p>`)}</div>${KEY}`,
	},


	standards: {
		label: 'Ours, and the nearest idea in a standard',
		html: pairs(['In minetl', 'Nearest in a standard'], [
			`<div class="row"><span>${shared('house')}</span>${wire('compare')}<span>${say('House', 'schema.org')}</span></div>`,
			`<div class="row"><span>${shared('document')}</span>${wire('compare')}<span>${say('CreativeWork', 'schema.org')}</span></div>`,
			`<div class="row"><span>${shared('ghosts')}</span>${wire('not a match')}<span>${say('numberOfRooms', 'also a count in a house, and not the same thing')}</span></div>`,
		]),
	},


	evolution: {
		label: 'Align, convert or extend',
		html: `${cols(3, [
			card('', 'Align', '', `<p>The idea is known under another name.</p><p>${own('Geister')} → ${shared('ghosts')}</p>`),
			card('', 'Convert', '', `<p>The idea is known, in another form.</p><p>${own('30 ft')} → ${shared('9.1 m')}</p>`),
			card('to', 'Extend', '', `<p>The idea is new, so the model gains it, with a definition and its evidence.</p><p>${own('LAST_SEEN')} → ${shared('+ last_seen')}</p>`),
		])}${KEY}`,
	},


	bounds: {
		label: 'What each change has to pass before it goes live by itself',
		html: cols(3, [
			card('', 'Map', 'a column or a code', '<p>98% of its values fit, and at most 1 house in 1,000 shows something else.</p>'),
			card('', 'Add', 'a property or a term', '<p>It touches only values that had no meaning.</p>'),
			card('', 'Rename', '', '<p>The tables are the same but for the name.</p>'),
			card('', 'Merge', 'two into one', '<p>No record gives the two different values, and a blind second look agrees.</p>'),
			card('', 'Split', 'one into two', '<p>Every value falls on one side, and none is lost.</p>'),
			card('dashed', 'Undo', '', '<p>Always allowed. A change that fails its test later is taken back.</p>'),
		]),
	},

	versions: {
		label: 'Three versions of the model, and why each differs',
		html: `<ol class="steps n3">${[
			step('1', 'March', '', `<p><code class="diff">+ last_seen</code></p><p>Three offices state it, and nothing in the model fitted.</p>`),
			step('2', 'April', '', `<p><code class="diff">n_ghosts → ghosts</code></p><p>Merged: no record gave the two different values.</p>`),
			step('3', 'May', 'dashed', `<p><code class="diff">undo: GHOST_TOURS is ghosts</code></p><p>A new description says that it counts the tours.</p>`),
		].join('')}</ol>`,
	},


	adaptation: {
		label: 'A new column arrives, and gets its meaning',
		html: `<ol class="steps">${[
			step('1', 'Notice', '', `<p>A source has a new column.</p><p>${own('Geister')} <code>1</code> <code>7</code></p>`),
			step('2', 'Propose', 'model', `<p>${ai('first look')} ${shared('ghosts')}</p><p>${ai('second, blind')} ${shared('ghosts')}</p><p>${good('they agree')}</p>`),
			step('3', 'Trial', '', `<p>Built to one side and compared.</p>${bar(99.4, '99.4% fit')}${facts([['needed to fit', '98%'], ['values lost', '0'], ['shown values changed', '0']])}`),
			step('4', 'Apply', 'to', `<p>Live, with a row that says why.</p><p><code class="diff">+ Geister is ghosts</code></p>`),
			step('5', 'Watch', 'dashed', `<p>The same trial runs on later builds.</p><p>${bad('fails')} it is undone by itself</p>`),
		].join('')}</ol>${KEY}`,
	},

	choice: {
		label: 'How many ghosts at Raven Hall? Which answer is shown, and why',
		html: `<ol class="ranks">${[
			['1', 'A person’s correction', quiet('none'), ''],
			['2', 'A publisher’s own column', '<b class="won">3</b> <small>Town Hall</small>', 'this one is shown', 'win'],
			['3', 'Read by a rule from a publisher’s text', '<code>13</code> <small>Tourist Board</small>', 'kept beside it'],
			['4', 'Inferred by a model', quiet('not asked'), ''],
		].map(([n, who, what, why, kind = '']) => `<li class="${kind}"><i>${n}</i><b>${who}</b><span>${what}</span><small>${why}</small></li>`).join('')}</ol>`,
	},


	document: {
		label: 'A line in a letter becomes a value with its evidence',
		html: `<div class="join"><div class="page" aria-hidden="true"><small>Letter of 1987, page 2</small><i></i><i></i><i class="s"></i><mark>We counted seven on the stairs</mark><i></i><i></i><i class="s"></i><i></i></div>${wire('read')}${card(
			'to', 'Old Mill', 'a statement',
			facts([[shared('ghosts'), '7'], ['quote', '“We counted seven on the stairs”'], ['where', 'page 2, and the place on it'], ['read by', 'OCR and a rule, by name and version'], ['file', 'its SHA-256']]),
		)}</div>`,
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
			['Letters about 25 houses', 100, '140', ''],
			['less those already read', 36, '50 left', ''],
			['less the same file listed twice', 30, '42 left', 'good'],
		].map(([what, share, label, kind]) => `<span>${what}</span>${bar(share, label, kind)}`).join('')}</div><p class="verdict">${good('378 of 500')}<span>42 letters, each with a budget of 9 at most (3 to fetch and read it, 6 if a model has to be asked), so it runs</span></p>`,
	},

	silence: {
		label: 'A server that leaves rows out and says nothing, with made-up figures',
		html: `<div class="split"><div>${bar(87, 'asked for 1,000 rows, got 870, and no error', 'warn')}</div><div>${bar(100, '500 of 500', 'good')}${bar(74, '370 of 500', 'warn')}</div><div>${bar(100, '250', 'good')}${bar(100, '250', 'good')}${bar(100, '250', 'good')}${bar(48, '120 of 250', 'warn')}</div></div><p class="verdict">${good('found')}<span>halves are asked for until the rows that do not come are named, and the last good table stays</span></p>`,
	},


	context: {
		label: 'What minetl stands between',
		html: chain(4, [
			['Publishers', 'Offices, agencies, data portals', 'each serves its own way'],
			['minetl', 'One Python program that runs and exits', 'fetches, keeps, decodes, unifies, publishes'],
			['Public store', 'Open files: source tables and unified tables', 'the copy that lasts'],
			['Readers', 'Applications, SQL, notebooks', 'no account, no server of ours'],
		]),
	},

	layers: {
		label: 'Two layers, each made from the one below',
		html: `<div class="stack">${card('to', 'Unify', 'first version published, being rebuilt', `${seq(['Map to one vocabulary', 'Match records of one thing', 'Choose a value, keep the others'])}<small>Its rule: every value says which source it came from.</small>`)}<p class="up">made from, and can be made again</p>${card(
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


	backfill: {
		label: 'A backfill has no queue: each run works out what is left',
		html: flow(4, [
			['Wanted', 'What the policy asks for: letters about the houses within 5 km.'],
			['Held', 'The files already in the store.'],
			['Left', 'The difference, nearest first.', 'to'],
			['Slice', 'Up to 45 minutes of it. The next run starts again at step 1.', 'dashed'],
		]),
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
			pair(say('The joined table'), '', say('One file for each area', 'draft: today it is one file'), 'off'),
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
			['Join', 'All pairs, once, into houses.'],
			['Choose', 'One value for each property, one area at a time.'],
			['Publish', 'All of a run’s files, or none.', 'to'],
		]),
	},

	serving: {
		label: 'One request, from the cache down to the public store',
		html: flow(5, [
			['Ask', 'An application asks for one house by its id.'],
			['Cache', 'Asked before, at this commit? The answer is given at once.'],
			['Commit', 'Which commit is the newest? Asked at most every five minutes.'],
			['Shard', 'One small file, named by a hash of the id. Read from the public store, then kept.'],
			['Answer', 'The house’s line, with what the caller accepts, its publishers and its commit.', 'to'],
		]),
	},

	basins: {
		label: 'Abandoned mines, by river basin',
		html: `<svg class="basins" viewBox="-6 -6 ${RIVERS.size[0] + 12} ${RIVERS.size[1] + 12}" role="img" aria-label="Queensland, divided into its river basins. The more abandoned mines in a basin, the darker it is.">${RIVERS.basins.map(({ name, mines, path }) => `<path d="${path}" style="--much:${mines ? Math.round(12 + 88 * Math.sqrt(mines / MOST)) : 0}%"><title>${name}: ${mines.toLocaleString('en')}</title></path>`).join('')}${RIVERS.basins.filter(({ mines }) => mines >= 970).map(({ name, mines, at }) => `<text x="${at[0]}" y="${at[1]}">${name}<tspan x="${at[0]}" dy="1.15em">${mines.toLocaleString('en')}</tspan></text>`).join('')}</svg><p class="verdict"><span><b>Two maps that never met.</b> The darker a basin, the more of the register’s abandoned mines lie in it.</span></p>`,
	},

	stream: {
		label: 'A list of four pages, page by page',
		html: `${timeline([['Page 1', '', [0, 14, 'get'], [14, 14, 'decode', 'mid'], [28, 14, 'write', 'to']], ['Page 2', '', [14, 14, 'get'], [28, 14, 'decode', 'mid'], [42, 14, 'write', 'to']], ['Page 3', '', [28, 14, 'get'], [42, 14, 'decode', 'mid'], [56, 14, 'write', 'to']], ['Page 4', '', [42, 14, 'get'], [56, 14, 'decode', 'mid'], [70, 14, 'write', 'to']], ['Today', 'step by step', [0, 56, 'get all four'], [56, 22, 'decode', 'mid'], [78, 22, 'write', 'to']]])}<p class="verdict"><span><b>Three pages in memory at most, however long the list.</b> The first rows are ready while the third page is still on its way.</span></p>`,
	},

	tracing: {
		label: 'One run, as a trace',
		html: `${timeline([
			['run', '4.2 s', [0, 100, '', 'all']],
			['fetch', 'xx_town_hall, 1.1 s', [2, 26, '']],
			['fetch', 'xx_tourist_board, 1.9 s', [2, 45, '']],
			['decode', 'xx_town_hall', [28, 10, '', 'mid']],
			['decode', 'xx_tourist_board', [47, 9, '', 'mid']],
			['commit', '6 files, 1.6 s', [58, 40, '', 'to']],
		])}<p class="verdict"><span><b>Where did the time go?</b> Each step is a line, inside the step that started it. The times are made up.</span></p>`,
	},

	runners: {
		label: 'Three computers, one catalogue',
		html: `${cols(3, [
			card('', 'Computer 1', '<code>--part 1/3</code>', list(['Town Hall'])),
			card('', 'Computer 2', '<code>--part 2/3</code>', list(['Tourist Board'])),
			card('', 'Computer 3', '<code>--part 3/3</code>', list(['Ghost Society'])),
		])}<p class="verdict"><span><b>No two take the same source,</b> and nobody hands out the work: the name of a source decides whose it is.</span></p>`,
	},

	roadmap: {
		label: 'Where minetl stands',
		html: cols(3, [
			card('to', 'Works today', 'built', list(['The source layer: fetch, keep as served, decode', 'A connector for each protocol, and a catalogue of settings', 'Runs that resume, check and publish', 'Two public datasets, with a card for each source'])),
			card('model', 'Being built', 'designed', list(['The unify layer: vocabulary, mapping, matching, choice', 'A store in a folder or an S3 bucket'])),
			card('dashed', 'Draft', 'designed, not started', list(['Polyfills, and the rules that allow them', 'An API that streams its answers', 'Streaming from the server to the table', 'Schedules, several computers and tracing'])),
		]),
	},

	flood: {
		label: 'Ghosts cannot cross running water. How much rain cuts them off?',
		get html() { return flood(FLOOD); },
	},
	versus: {
		label: 'What it costs',
		html: glance(PRODUCTS, [
			['Running parts', 'always on', count(0, 'none'), count(4, to('https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/overview.html', '4')), count(6, to('https://docs.airbyte.com/platform/understanding-airbyte/high-level-view', '6 or more')), count(0, 'none of yours')],
			['People', 'full-time, estimated', '0.1 to 0.2', '0.5 to 1', '0.3 to 0.5', '0.1 to 0.3'],
			['Total to operate', 'a year, estimated', sum('$200', 'a machine, 2 hours a day'), sum('$6,100', 'Airflow, a warehouse'), sum('$2,300', 'a server, a warehouse'), sum('$7,300', 'rows, a warehouse')],
			['Total cost to own', 'a year with people, estimated', sum('$14k–27k', '', split(0.2, 20.4)), sum('$74k–142k', '', split(6.1, 102)), sum('$43k–70k', '', split(2.3, 54.4)), sum('$21k–48k', '', split(7.3, 27.2))],
		], 2) + '<p class="legend"><span><i class="key machines"></i>machines and services</span><span><i class="key people"></i>people</span><span>each bar is the middle of its range</span></p>',
	},
	choose: {
		label: 'What you get for it',
		html: glance(PRODUCTS, [
			['Portability', 'where it runs, what you keep', 'any computer with Python; open files', 'your servers or a managed one; tables in your warehouse', 'Kubernetes, on your server or theirs; tables in your warehouse', 'their cloud; tables in Snowflake'],
			['Simplicity', 'to the first table', 'one command', 'two tools, a database, and code for each source', 'an installer, then forms', 'two accounts, then forms'],
			['Flexibility', 'a new source', 'a few lines for 11 kinds of service, or a Python class', 'anything you can write in Python', to('https://docs.airbyte.com/integrations', 'hundreds of connectors') + ', or build one', to('https://www.fivetran.com/connectors', 'hundreds of connectors') + ', or write one'],
			['Many computers', 'at once', tick(false, `one today; sharing is a <a href="${BASE}/guide/runs/#runners">draft</a>`), tick(true, to('https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/executor/index.html', 'yes')), tick(true, to('https://docs.airbyte.com/platform/operator-guides/scaling-airbyte', 'yes')), tick(true, 'yes')],
		]),
	},
	ripple: {
		label: 'How far one change travels',
		html: tabs('ripple', [
			['A number is corrected', ripple([['1 of 12 pages', 'on'], ['1 table', 'on'], ['1 source', 'on'], ['not needed', ''], ['1 map area', 'on'], ['1 commit', 'on']]), 'No name, position or key changed, so matching is skipped. Only houses in that map area (a country, or a cell of a grid in one) are chosen again.'],
			['Rows are reordered', ripple([['12 of 12 pages', 'on'], ['1 table', 'on'], ['the same', 'stop'], ['not needed', ''], ['not needed', ''], ['source only', 'on']]), 'Every page differs, and what they say does not. The change stops at the statements.'],
			['A column is understood', ripple([['none', ''], ['none', ''], ['1 source', 'on'], ['not needed', ''], ['areas it covers', 'on'], ['1 commit', 'on']]), 'The bytes are the same and their meaning is new. No publisher is asked again.'],
			['Nothing changed', ripple([['same bytes', 'stop'], ['not needed', ''], ['not needed', ''], ['not needed', ''], ['not needed', ''], ['none', '']]), 'This office gives no date that can be trusted, so its pages are fetched and found to be the same. Where there is such a date, a small request or two is enough.'],
		]),
	},

};

/** The figure of that name, on one line: Markdown ends HTML at an empty one. */
export function figure(name) {
	const found = FIGURES[name];
	if (!found) throw new Error(`no figure is called "${name}": see site/scripts/figures.mjs`);
	return `<figure class="fig fig-${name}${found.top ? ' staged' : ''} not-content" aria-label="${found.label}">${found.top ?? `<figcaption>${found.label}</figcaption>`}${keyed(found.html).replace(/\s*\n\s*/g, '')}</figure>`;
}
