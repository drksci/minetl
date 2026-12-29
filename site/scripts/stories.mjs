// Acme County, the made-up example of the whole guide, and its three stories. A story is followed through the stages of minetl,
// from what an office publishes to what an application is given. A page of a story shows all its stages; the page of a stage shows
// that stage of each story it is in. The offices' files are in `examples/acme`, and `examples/acme.py` runs the built stages.

import { BASE } from './pages.mjs';
import { STATED, WORKED, bone, card, chip, facts, good, bad, line, mapped, offer, own, quiet, shared, squares, tabs, tree, wire } from './parts.mjs';

/** The stages in their order: the page that explains it, and whether it is built. */
const STAGES = {
	pull: ['Pull', 'pull', true],
	read: ['Read', 'read', true],
	write: ['Write', 'write', true],
	errata: ['Errata', 'errata', false],
	map: ['Map', 'map', false],
	match: ['Match', 'match', false],
	polyfill: ['Polyfill', 'polyfill', false],
	ripple: ['Ripple', 'ripple', false],
	api: ['API', 'api/read', false],
};

const code = (...lines) => `<div class="mini code">${lines.map((l) => `<code>${l}</code>`).join('')}</div>`;
const io = (from, does, to) => `<div class="join">${from}${wire(does)}${to}</div>`;
const stack = (...cards) => `<div class="stack">${cards.join('')}</div>`;
const fixed = chip('good', 'corrected');
const gap = (text = 'not asked') => chip('gap', text);

/** What an application sees of a house. `ghosts` is what the stories are about. */
export const house = (name, ghosts, more = []) =>
	tree([line(0, 'house {', '', '', 'brace'), line(1, 'name', name, STATED), line(1, 'status', 'HAUNTED', STATED), ...ghosts, ...more, line(0, '}', '', '', 'brace')], 'GET', '/graphql?id=House');

export const STORIES = {
	twins: {
		title: 'Twins',
		asks: 'Two lists, one house',
		about: 'Two offices list Raven Hall. One says 3 ghosts, the other 13.',
		stages: {
			pull: [io(card('from', 'Two offices', '', facts([['Town Hall', '<code>town_hall.csv</code>'], ['Tourist Board', '<code>tourist_board.geojson</code>']])), 'anything new?', card('to', 'Both are fetched', '', facts([['Town Hall', good('first time')], ['Tourist Board', good('first time')]]))),
				'<b>Look before taking.</b> From now on a short question is enough to learn that a list has not changed.'],
			read: [io(card('', 'One polite request', 'to each office', code('GET /tourist_board.geojson')), 'answer', card('from', 'What came back', 'as it came', code('"title": "Raven Hall (Haunted!)"', '"about": "13 ghosts, best seen', '&nbsp; at midnight"'))),
				'<b>One connector for each format, not for each office.</b> A new office is a few lines of settings.'],
			write: [io(card('from', 'The answer', '', code('1,RAVEN HALL,3,30,HAUNTED')), 'keep, then decode', stack(card('', 'The bytes', 'never changed', '<code>sha256 4cef3028…</code>'), card('to', 'A table', 'in the office’s own words', facts([[own('HOUSE_NM'), 'RAVEN HALL'], [own('GHOST_CT'), '3']])))),
				'<b>What was said is kept as it was said.</b> Any table can be made again from the bytes.'],
			map: [`<div class="rows"><div class="row top"><span>Their words</span><span></span><span>Shared words</span></div>${[
				mapped('GHOST_CT', '3', 'as written', shared('ghosts'), '3'),
				mapped('HT_FT', '30', 'feet to metres', shared('height_m'), '9.1'),
				mapped('about', '13 ghosts, best seen…', 'read by a rule', shared('ghosts'), '13'),
			].join('')}</div>`, '<b>Three columns, one vocabulary.</b> One office has a column for ghosts. The other hides the number in a sentence.'],
			match: [`<div class="match">${card('from', 'RAVEN HALL', 'Town Hall', '')}<div class="near"><svg viewBox="0 0 200 84" aria-hidden="true"><circle cx="100" cy="42" r="38" class="ring"/><path d="M86 42 114 42" class="line"/><circle cx="86" cy="42" r="5" class="a"/><circle cx="114" cy="42" r="5" class="b"/></svg><b>11 m apart</b></div>${card('from', 'Raven Hall (Haunted!)', 'Tourist Board', '')}</div><ul class="proof"><li>${good('✓')} near enough to be one house</li><li>${good('✓')} the names agree, once “Haunted!” is set aside</li></ul>`,
				'<b>One house.</b> The reasons are kept, so anyone can see why.'],
			api: [house('RAVEN HALL', [line(1, 'ghosts', '3', `<small>Tourist Board said 13</small> ${STATED}`, 'new'), line(1, 'height_m', '9.1', WORKED)]),
				'<b>One answer, and the other one is not lost.</b> A number in a column is shown before a number read out of a sentence.'],
		},
	},
	gap: {
		title: 'Gap',
		asks: 'A number that nobody typed',
		about: 'No list says how many ghosts the Old Mill has. A letter of 1987 does.',
		stages: {
			pull: [io(card('from', 'Two offices', '', facts([['Town Hall', 'a list of houses'], ['Ghost Society', 'a list of letters']])), 'what to take?', card('to', 'The lists, not the letters', '', facts([['Lists', good('fetched')], ['Letters', quiet('address only')]]))),
				'<b>Take what is cheap, and note where the rest is.</b> A letter is fetched when somebody needs what is in it.'],
			write: [io(card('from', 'The answer', '', code('3,OLD MILL,,41,HAUNTED')), 'decode', card('to', 'A table', 'in the office’s own words', facts([[own('HOUSE_NM'), 'OLD MILL'], [own('GHOST_CT'), quiet('empty')], [own('HT_FT'), '41']]))),
				'<b>An empty cell stays empty.</b> Nothing is guessed here.'],
			map: [`<div class="rows"><div class="row top"><span>Their words</span><span></span><span>Shared words</span></div>${mapped('HT_FT', '41', 'feet to metres', shared('height_m'), '12.5')}<div class="row"><span>${own('GHOST_CT')}<small>empty</small></span>${wire('nothing there')}<span>${shared('ghosts')}${gap()}</span></div></div>`,
				'<b>A gap has a reason.</b> “Not asked” means that it could be filled, and nobody has asked yet.'],
			polyfill: [`<ol class="stairs n3">${[
				['The lists', 'budget 0', 'no list has a number', quiet('nothing'), ''],
				['The letter, scanned', 'budget 3', '“We counted <b>seven</b> on the stairs.”', good('found'), 'win'],
				['An AI model', 'budget 6', 'only for what is still unclear', quiet('not needed'), 'off'],
			].map(([what, cost, saw, end, kind]) => `<li class="card ${kind}"><header><b>${what}</b></header><span class="cost">${cost}</span><p>${saw}</p>${end}</li>`).join('')}</ol>`,
				'<b>The cheapest place first.</b> The first one that answers is used, and the rest is not touched.'],
			api: [house('OLD MILL', [line(1, 'ghosts', '7', `<small>letter of 1987, page 2</small> ${WORKED}`, 'new'), line(1, 'height_m', '12.5', WORKED)]),
				'<b>The application asked the same question as before.</b> Now it gets a number, and where the number is from.'],
		},
	},
	typo: {
		title: 'Typo',
		asks: 'Two zeros too many',
		about: 'On Tuesday the Town Hall’s list gives Gloom Cottage 1,300 ghosts. On Monday it was 13.',
		stages: {
			pull: [`<div class="cols n3">${[['Town Hall', 1, good('changed')], ['Tourist Board', 0, quiet('the same')], ['Ghost Society', 0, quiet('the same')]].map(([who, on, says]) => card(on ? 'to' : '', who, '', `<div class="runs">${squares(1, on)}</div><p>${says}</p>`)).join('')}</div>`,
				'<b>One list of three is fetched.</b> The other two offices say that nothing changed.'],
			write: [io(card('', 'Monday', 'kept', facts([[own('GHOST_CT'), '13'], ['bytes', '<code>4cef3028…</code>']])), 'a new version', card('to', 'Tuesday', 'kept beside it', facts([[own('GHOST_CT'), '<b>1300</b>'], ['bytes', '<code>4d45b2be…</code>']]))),
				'<b>Nothing is overwritten.</b> Both versions can be opened, and compared.'],
			errata: [io(stack(card('from', 'town_hall', 'theirs, never changed', facts([[own('GHOST_CT'), '1300']])), card('dashed', 'town_hall_errata', 'ours, beside it', facts([['says', '<code>replace</code> with 13'], ['because', 'two zeros too many'], ['holds while', 'the list says 1300'], ['by', 'a named person']]))), 'laid over a copy', card('to', shared('ghosts'), '', facts([['shown', '<b>13</b>'], ['origin', fixed], ['also said', '1300, by the Town Hall']]))),
				'<b>We say what we think is wrong, and never touch their list.</b> If the Town Hall fixes it, our note no longer applies by itself.'],
			ripple: [`<ol class="lanes n4">${[['List', '1 of 3', 'on'], ['Match', 'not needed', ''], ['House', '1 of 3', 'on'], ['Publish', '1 time', 'on']].map(([what, says, state]) => `<li class="${state || 'idle'}"><b>${what}</b><i></i><small>${says}</small></li>`).join('')}</ol>`,
				'<b>Only Gloom Cottage is worked out again.</b> No name or position changed, so matching is skipped.'],
			api: [house('GLOOM COTTAGE', [line(1, 'ghosts', '13', `<small>Town Hall says 1300</small> ${fixed}`, 'new'), line(1, 'height_m', '5.5', WORKED)]),
				'<b>The right number, and the wrong one beside it.</b> Whoever has the page of another house open does not have to load it again.'],
		},
	},
};

/** Where in minetl we are: all the stages, with those that count here. */
const track = (lit) => `<ol class="track">${Object.entries(STAGES).map(([key, [name, page, built]]) => `<li class="${lit.includes(key) ? 'lit' : ''}${built ? '' : ' plan'}"><a href="${BASE}/guide/${page}/">${name}</a></li>`).join('')}</ol>`;
const DESIGNED = '<p class="legend">Dashed stages are designed, and not built yet.</p>';

/** One story, stage by stage. */
export const story = (key) => {
	const { asks, stages } = STORIES[key];
	return { label: asks, html: `${tabs(key, Object.entries(stages).map(([stage, [html, note]]) => [STAGES[stage][0], html, note, STAGES[stage][2] ? '' : 'plan']))}${DESIGNED}` };
};
/** One stage, in each story that it is in. */
export const stage = (key) => {
	const [name] = STAGES[key];
	const shown = Object.entries(STORIES).filter(([, { stages }]) => stages[key]);
	const views = shown.map(([, { title, stages }]) => [title, ...stages[key]]);
	return { label: views.length > 1 ? `${name}, in ${views.length} of the stories` : `${name}, in the story “${views[0][0]}”`, html: `${track([key])}${views.length > 1 ? tabs(`at_${key}`, views) : `${views[0][1]}<p class="verdict"><span>${views[0][2]}</span></p>`}` };
};
/** The stories, as cards that lead to their pages. */
export const stories = () =>
	`<div class="cards n3">${Object.entries(STORIES).map(([key, { title, asks, about, stages }]) => {
		const names = Object.keys(stages);
		return `<a class="tile" href="${BASE}/guide/examples/${key}/"><span class="shot">${PICTURES[key]}</span><span class="path">${[names[0], names.at(-2), names.at(-1)].map((s) => `<em>${STAGES[s][0]}</em>`).join('')}</span><b>${title}</b><p>${asks}. ${about}</p><small>${names.length} stages</small></a>`;
	}).join('')}</div>`;
const PICTURES = {
	twins: `<div class="mini"><span>${own('RAVEN HALL')} 3</span><span>${own('Raven Hall (Haunted!)')} 13</span><i>↓</i><span>${shared('one house')}</span></div>`,
	gap: `<div class="mini"><span><b>OLD MILL</b></span><span class="pair">${shared('ghosts')}${bone(3, 'wait')}</span><i>↓</i><span>“We counted <mark>seven</mark>”</span></div>`,
	typo: `<div class="mini"><span><b>GLOOM COTTAGE</b></span><span>${bad('1300')}</span><i>↓</i><span>${shared('ghosts')} <b>13</b></span></div>`,
};

/** The Old Mill as a query asks for it. Only the two gaps differ from step to step. */
const mill = (ghosts, built, known = true) => {
	const v = (width, text, tag) => (known ? [text, tag] : [bone(width), '']);
	return [
		line(0, 'house {', '', '', 'brace'),
		line(1, 'name', ...v(5, 'OLD MILL', STATED)),
		line(1, 'status', ...v(5, 'HAUNTED', STATED)),
		line(1, 'height_m', ...v(2, '12.5', WORKED)),
		...ghosts,
		...built,
		line(1, 'documents {', '', '', 'brace'),
		line(2, 'title', ...v(9, 'Letter of 1987', STATED)),
		line(1, '}', '', '', 'brace'),
		line(0, '}', '', '', 'brace'),
	];
};
const empty = (key, width, says) => line(1, key, bone(width, 'gap'), gap(says));
/** One query, before and after a polyfill: the query is the skeleton of its answer. */
export const FILL = [
	['1 Check', tree(mill([line(1, 'ghosts', bone(1.5))], [line(1, 'built', bone(2.5))], false), 'HEAD', '/collections/house/items/3', ['Minetl-Cells: source=2, derived=1, inferred=0, missing=2', 'Minetl-Budget: 9']),
		'<b>Is it worth asking?</b> No values yet, only how many there are, and the budget to fill the rest.'],
	['2 Read', tree(mill([empty('ghosts', 1.5)], [empty('built', 2.5)]), 'GET', '/graphql?id=House'),
		'<b>The answer comes at once.</b> What is known is there. A gap says that it is one, and why.'],
	['3 Options', tree(mill([empty('ghosts', 1.5), offer('read the scanned letter', 3, true), offer('ask an AI model', 6)], [empty('built', 2.5), offer('ask an AI model', 6, true)]), 'OPTIONS', '/collections/house/items/3'),
		'<b>What could fill each gap?</b> Its polyfills, the lightest first.'],
	['4 Request', tree(mill([line(1, 'ghosts', bone(1.5, 'wait'), chip('wait', 'on its way'))], [empty('built', 2.5, 'over budget')]), 'POST', '/requests', ['Authorization: a grant with a budget of 5']),
		'<b>Fill what fits.</b> The ghosts take 3, and are on their way. The year takes 6, so it stays a gap.'],
	['5 Filled', tree(mill([line(1, 'ghosts', '7', `<small>letter of 1987, page 2</small> ${WORKED}`, 'new')], [empty('built', 2.5)]), 'GET', '/graphql?id=House'),
		'<b>The same query, after the next run.</b> The application changed nothing. The number brings its evidence.'],
];

/** Raven Hall, as three callers see it. */
const raven = (height, heightTag, owner, ownerTag) => house('RAVEN HALL', [line(1, 'ghosts', '3', STATED), line(1, 'height_m', height, heightTag), line(1, 'owner', owner, ownerTag), empty('built', 2.5)]);
const AI = chip('ai', 'AI, 0.8 sure');
export const ACCEPT = [
	['Anything', raven('9.1', WORKED, 'Lady Raven', AI), '<b>Every value says how it came to be.</b> Only the year is missing.'],
	['At least 0.9 sure', raven('9.1', WORKED, bone(5, 'out'), 'left out: not sure enough'), '<b>The caller sets the bar.</b> A value below it is left out, and the answer says so.'],
	['Only what was stated', raven(bone(2, 'out'), 'left out: worked out', bone(5, 'out'), 'left out: AI'), '<b>Left out is not missing.</b> The caller learns that a value exists, and what kind.'],
];
