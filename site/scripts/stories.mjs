// Acme County, the made-up example of the whole guide, and its three stories. A story is followed through the stages of minetl,
// from what an office publishes to what an application is given. A page of a story shows all its stages; the page of a stage shows
// that stage of each story it is in. The offices' files are in `examples/acme`, and `examples/acme.py` runs the built stages.

import { BASE } from './pages.mjs';
import { WORK } from './work.mjs';
import { bone, card, chip, facts, good, bad, line, mapped, mark, named, own, quiet, shared, stagebar, sure, tabs, tree, value, wire } from './parts.mjs';

/** The stages in their order: the page that explains it, and whether it is built. */
const STAGES = {
	pull: ['Pull', 'pull', true],
	read: ['Read', 'read', true],
	write: ['Write', 'write', true],
	store: ['Store', 'store', true],
	errata: ['Errata', 'errata', false],
	map: ['Map', 'map', false],
	match: ['Match', 'match', false],
	polyfill: ['Polyfill', 'polyfill', false],
	ripple: ['Ripple', 'ripple', false],
	api: ['API', 'api/read', false],
};

const io = (from, does, to) => `<div class="join">${from}${wire(does)}${to}</div>`;
const stack = (...cards) => `<div class="stack">${cards.join('')}</div>`;
const fixed = mark('corrected');
const gap = (text = 'not asked') => chip('gap', text);

/** What an application sees of a house. `ghosts` is what the stories are about. */
const HOUSES = { 'RAVEN HALL': [1, 30, '9.1'], 'GLOOM COTTAGE': [2, 18, '5.5'], 'OLD MILL': [3, 41, '12.5'] };
const cellOf = (row, column, text) => `<code>town_hall</code> row ${row}, ${own(column)}${text ? ` “${text}”` : ''}`;
const stated = (key, text, row, column) => value(key, text, { how: 'stated', by: 'Town Hall', from: cellOf(row, column) });
const height = (name) => value('height_m', HOUSES[name][2], { how: 'formula', by: '<code>feet-to-metres</code>', from: cellOf(HOUSES[name][0], 'HT_FT', HOUSES[name][1]) });
const LETTER = '<code>letters/old-mill.pdf</code>, page 2, ';
const COUNTED = { how: 'read', by: '<code>ghosts-from-letters</code>', from: `${LETTER}“We counted seven on the stairs.”`, confidence: 0.94, polyfill: true };
const SIGNED = { how: 'model', by: '<code>owner-from-letters-ai</code>, with the model’s name', from: `${LETTER}“Come and take them out of my mill. M. Moss”`, confidence: 0.8, polyfill: true };
export const house = (name, ghosts, more = []) =>
	tree([line(0, 'house {', '', '', 'brace'), stated('name', name, HOUSES[name][0], 'HOUSE_NM'), stated('status', 'HAUNTED', HOUSES[name][0], 'STATUS'), ...ghosts, ...more, line(0, '}', '', '', 'brace')], 'GET', '/graphql?id=House');

export const STORIES = {
	twins: {
		title: 'Twins',
		asks: 'Two lists, one house',
		about: 'Two offices list Raven Hall. One says 3 ghosts, the other 13.',
		stages: {
			pull: ['', '<b>Look before taking.</b> From now on a short question is enough to learn that a list has not changed.'],
			read: ['', '<b>One connector for each format, not for each office.</b> A new office is a few lines of settings.'],
			write: ['', '<b>What was said is kept as it was said.</b> Any table can be made again from the bytes.'],
			map: [`<div class="rows"><div class="row top"><span>Their words</span><span></span><span>Shared words</span></div>${[
				mapped('GHOST_CT', '3', 'as written', shared('ghosts'), '3'),
				mapped('HT_FT', '30', 'feet to metres', shared('height_m'), '9.1'),
				mapped('about', '13 ghosts, best seen…', 'read by a rule', shared('ghosts'), '13'),
			].join('')}</div>`, '<b>Three columns, one vocabulary.</b> One office has a column for ghosts. The other hides the number in a sentence.'],
			match: [`<div class="match">${card('from', 'RAVEN HALL', 'Town Hall', '')}<div class="near"><svg viewBox="0 0 200 84" aria-hidden="true"><circle cx="100" cy="42" r="38" class="ring"/><path d="M86 42 114 42" class="line"/><circle cx="86" cy="42" r="5" class="a"/><circle cx="114" cy="42" r="5" class="b"/></svg><b>11 m apart</b></div>${card('from', 'Raven Hall (Haunted!)', 'Tourist Board', '')}</div><ul class="proof"><li>${good('✓')} near enough to be one house</li><li>${good('✓')} the names agree, once “Haunted!” is set aside</li></ul>`,
				'<b>One house.</b> The reasons are kept, so anyone can see why.'],
			api: [house('RAVEN HALL', [value('ghosts', '3', { how: 'stated', by: 'Town Hall', from: cellOf(1, 'GHOST_CT', '3'), said: '2 answers. The other is 13, by the Tourist Board' }, 'new'), height('RAVEN HALL')]),
				'<b>One answer, and the other one is not lost.</b> A number in a column is shown before a number read out of a sentence.'],
		},
	},
	gap: {
		title: 'Gap',
		asks: 'A number that nobody typed',
		about: 'No list says how many ghosts the Old Mill has. A letter of 1987 does.',
		stages: {
			pull: ['', '<b>Take what is cheap, and note where the rest is.</b> A letter is fetched when somebody needs what is in it.'],
			write: ['', '<b>An empty cell stays empty.</b> Nothing is guessed here.'],
			map: [`<div class="rows"><div class="row top"><span>Their words</span><span></span><span>Shared words</span></div>${mapped('HT_FT', '41', 'feet to metres', shared('height_m'), '12.5')}<div class="row"><span>${own('GHOST_CT')}<small>empty</small></span>${wire('nothing there')}<span>${shared('ghosts')}${gap()}</span></div></div>`,
				'<b>A gap has a reason.</b> “Not asked” means that it could be filled, and nobody has asked yet.'],
			polyfill: [`<ol class="stairs n3">${[
				['The lists', 'budget 0', 'no list has a number', quiet('nothing'), ''],
				['The letter, scanned', 'budget 3', '“We counted <b>seven</b> on the stairs.”', good('found'), 'win'],
				['An AI model', 'budget 6', 'only for what is still unclear', quiet('not needed'), 'off'],
			].map(([what, cost, saw, end, kind]) => `<li class="card ${kind}"><header><b>${what}</b></header><span class="cost">${cost}</span><p>${saw}</p>${end}</li>`).join('')}</ol>`,
				'<b>The smallest budget first.</b> The first one that answers is used, and the rest is not touched.'],
			api: [house('OLD MILL', [value('ghosts', '7', COUNTED, 'new'), height('OLD MILL')]),
				'<b>The application asked the same question as before.</b> Now it gets a number, and where the number is from.'],
		},
	},
	typo: {
		title: 'Typo',
		asks: 'Two zeros too many',
		about: 'On Tuesday the Town Hall’s list gives Gloom Cottage 1,300 ghosts. On Monday it was 13.',
		stages: {
			pull: ['', '<b>One list of three is fetched.</b> The other two offices say that nothing changed.'],
			write: ['', '<b>Nothing is overwritten.</b> Both versions can be opened, and compared.'],
			errata: [io(stack(card('from', 'town_hall', 'theirs, never changed', facts([[own('GHOST_CT'), '1300']])), card('dashed', 'town_hall_errata', 'ours, beside it', facts([['says', '<code>replace</code> with 13'], ['because', 'two zeros too many'], ['holds while', 'the list says 1300'], ['by', 'a named person']]))), 'laid over a copy', card('to', shared('ghosts'), '', facts([['shown', '<b>13</b>'], ['origin', fixed], ['also said', '1300, by the Town Hall']]))),
				'<b>We say what we think is wrong, and never touch their list.</b> If the Town Hall fixes its list, our note is dropped automatically.'],
			ripple: [`<ol class="lanes n4">${[['List', '1 of 3', 'on'], ['Match', 'not needed', ''], ['Houses', '1 map area', 'on'], ['Publish', '1 time', 'on']].map(([what, says, state]) => `<li class="${state || 'idle'}"><b>${what}</b><i></i><small>${says}</small></li>`).join('')}</ol>`,
				'<b>Only Acme County is worked out again.</b> No name or position changed, so matching is skipped.'],
			api: [house('GLOOM COTTAGE', [value('ghosts', '13', { how: 'corrected', by: 'a named person', from: `<code>town_hall_errata</code>, “two zeros too many”`, said: '2 answers. The other is 1300, by the Town Hall' }, 'new'), height('GLOOM COTTAGE')]),
				'<b>The right number, and the wrong one beside it.</b> Whoever has the page of another house open does not have to load it again.'],
		},
	},
};

const ORDER = Object.keys(STAGES);
/** Where in minetl we are, in one small line: a tick for each stage, filled up to this one, which is named. */
const track = (key) => {
	const at = ORDER.indexOf(key);
	const ticks = ORDER.map((one, i) => `<a class="${i <= at ? 'done' : ''}"${i === at ? ' aria-current="step"' : ''} href="${BASE}/guide/${STAGES[one][1]}/" title="${STAGES[one][0]}" aria-label="${STAGES[one][0]}"></a>`);
	return `<figcaption class="at"><nav class="ticks" aria-label="Stages">${ticks.join('')}</nav>${named(STAGES[key][0], at + 1, ORDER.length, STAGES[key][2])}</figcaption>`;
};

/** The steps of a stage in one story: what is done, on what, and what comes of it. */
const work = (key, story) => `<ol class="work">${WORK[key][story].steps.map(([does, on, gives]) => `<li><b>${does}</b><span>${on}</span><em>${gives}</em></li>`).join('')}</ol>`;
/** One story, stage by stage: the drawing of a stage that has one, or else its steps. */
export const story = (key) => {
	const { asks, stages } = STORIES[key];
	return { label: asks, top: '', html: stagebar(key, ORDER.map((stage) => {
		const [html = '', note = ''] = stages[stage] ?? [];
		return [STAGES[stage][0], html || work(stage, key), note, STAGES[stage][2], STAGES[stage][1]];
	})) };
};
/** One stage, in each story. */
export const stage = (key) => ({ label: `${STAGES[key][0]}, in each story`, top: track(key), html: tabs(`at_${key}`, Object.entries(STORIES).map(([name, { title }]) => [title, work(key, name), ''])) });
/** The stories against some stages, in a few words each. */
export const grid = (label, keys) => ({
	label,
	html: `<table class="glance grid"><thead><tr><td></td>${Object.entries(STORIES).map(([key, { title }]) => `<th scope="col"><a href="${BASE}/guide/examples/${key}/">${title}</a></th>`).join('')}</tr></thead><tbody>${keys.map((key) => `<tr><th scope="row"><a href="${BASE}/guide/${STAGES[key][1]}/#examples">${STAGES[key][0]}</a></th>${Object.entries(STORIES).map(([name, { title }]) => `<td data-name="${title}"><span>${WORK[key][name].short}</span></td>`).join('')}</tr>`).join('')}</tbody></table>`,
});
/** The drawing of one stage of a story, by itself. */
export const drawing = (label, name, key) => ({ label, html: `${STORIES[name].stages[key][0]}<p class="verdict"><span>${STORIES[name].stages[key][1]}</span></p>` });
/** The stories, as cards that lead to their pages. */
export const stories = () =>
	`<div class="cards n3">${Object.entries(STORIES).map(([key, { title, asks, about, stages }]) => {
		const names = Object.keys(stages);
		return `<a class="tile" href="${BASE}/guide/examples/${key}/"><span class="shot">${PICTURES[key]}</span><span class="path">${[names[0], names.at(-2), names.at(-1)].map((s) => `<em>${STAGES[s][0]}</em>`).join('')}</span><b>${title}</b><p>${asks}. ${about}</p><small>${ORDER.length} stages</small></a>`;
	}).join('')}</div>`;
const PICTURES = {
	twins: `<div class="mini"><span>${own('RAVEN HALL')} 3</span><span>${own('Raven Hall (Haunted!)')} 13</span><i>↓</i><span>${shared('one house')}</span></div>`,
	gap: `<div class="mini"><span><b>OLD MILL</b></span><span class="pair">${shared('ghosts')}${bone(3, 'wait')}</span><i>↓</i><span>“We counted <mark>seven</mark>”</span></div>`,
	typo: `<div class="mini"><span><b>GLOOM COTTAGE</b></span><span>${bad('1300')}</span><i>↓</i><span>${shared('ghosts')} <b>13</b></span></div>`,
};

const empty = (key, width, says) => line(1, key, bone(width, 'gap'), gap(says));
/** The Old Mill, as three callers see it. */
const left = (key, width, why) => line(1, key, bone(width, 'out'), `left out: ${why}`);
const asked = (ghosts, metres, owner) => house('OLD MILL', [ghosts, metres, owner, empty('built', 2.5)]);
const [GHOSTS, METRES, OWNER] = [value('ghosts', '7', COUNTED), height('OLD MILL'), value('owner', 'M. Moss', SIGNED)];
export const ACCEPT = [
	['Anything', asked(GHOSTS, METRES, OWNER), '<b>Every value says how it came to be.</b> Open one to see by whom, and from what.'],
	['At least 0.9 sure', asked(GHOSTS, METRES, left('owner', 5, '0.8 sure')), '<b>The caller sets the bar.</b> A value below it is left out, and the answer says so.'],
	['Only what was stated', asked(left('ghosts', 1.5, 'derived'), left('height_m', 2, 'derived'), left('owner', 5, 'inferred')), '<b>Left out is not missing.</b> The caller learns that a value exists, and what kind.'],
];

/** Every way a value can be made, with one value of each. */
export const PROVENANCE = `<div class="prov"><div class="top"><span>Value</span><span>How</span><span>By</span><span>From</span><span>Sure</span></div>${[
	['ghosts', '3', 'stated', 'Town Hall', 'its own column, <code>GHOST_CT</code>', 1],
	['ghosts', '13', 'corrected', 'a named person', '1300, “two zeros too many”', 1],
	['height_m', '9.1', 'formula', '<code>feet-to-metres</code>', '30 feet, from the Town Hall', 1],
	['ghosts', '7', 'read', '<code>ghosts-from-letters</code>', 'a letter, page 2: “We counted seven…”', 0.94, 3],
	['owner', 'M. Moss', 'model', '<code>owner-from-letters-ai</code>', 'the same page: “…out of my mill. M. Moss”', 0.8, 6],
].map(([key, text, how, by, from, n, budget]) => `<div><span>${shared(key)} <b>${text}</b></span><span>${mark(how)}</span><span>${by}${budget ? `<small>polyfill, budget ${budget}</small>` : ''}</span><span>${from}</span><span>${sure(n)}</span></div>`).join('')}</div>`;
