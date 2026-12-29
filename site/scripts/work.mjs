// What is done at each stage, for each story: one line for each step, with what it works on and what comes of it. `short` is the
// same in a few words, for the grid of an overview. The numbers of the source stages are those of `examples/acme.py`, run twice.

import { own, shared } from './parts.mjs';

const c = (text) => `<code>${text}</code>`;

export const WORK = {
	pull: {
		twins: { short: '2 lists, both new', steps: [
			['Due?', 'neither list was ever taken', 'yes, both'],
			['Ask the Town Hall', c('GET /town_hall.csv'), '200, 175 bytes'],
			['Ask the Tourist Board', c('GET /tourist_board.geojson'), '200, 406 bytes'],
			['Remember', 'the name each server gives this version (ETag)', 'for next time'],
		] },
		gap: { short: '2 lists; a letter is noted', steps: [
			['Ask the Town Hall', c('GET /town_hall.csv'), '200, 175 bytes'],
			['Ask the Ghost Society', c('GET /ghost_society.csv'), '200, 60 bytes'],
			['Look at its row', c('letters/old-mill.pdf'), 'address kept, not fetched'],
		] },
		typo: { short: '1 list of 3 has changed', steps: [
			['Ask the Town Hall', c('If-None-Match: "4cef3028…"'), '<b>200</b>, a new list'],
			['Ask the Tourist Board', c('If-None-Match: "a2c92111…"'), '304, not changed'],
			['Ask the Ghost Society', c('If-None-Match: "84fed7b2…"'), '304, not changed'],
		] },
	},
	read: {
		twins: { short: '581 bytes, one at a time', steps: [
			['Take turns', 'both lists are on one server', 'one request at a time'],
			['Save', 'each answer goes to disk as it arrives', '175 and 406 bytes'],
			['Fingerprint', 'SHA-256 of each answer', c('4cef3028…')+' '+c('a2c92111…')],
		] },
		gap: { short: 'no request for the letter', steps: [
			['Save', 'the two lists', '175 and 60 bytes'],
			['Fingerprint', 'SHA-256 of each answer', c('4cef3028…')+' '+c('84fed7b2…')],
			['The letter', 'nobody needs it yet', '0 requests'],
		] },
		typo: { short: '1 answer read, 2 empty', steps: [
			['Save', 'the Town Hall’s new list', '177 bytes'],
			['Fingerprint', `${c('4d45b2be…')}, and last time ${c('4cef3028…')}`, 'it did change'],
			['The other two', 'a 304 has no content', 'nothing to read'],
		] },
	},
	write: {
		twins: { short: '2 tables, 5 rows', steps: [
			['Keep the bytes', c('raw/xx_town_hall/…'), 'as served'],
			['Note the fetch', c('snapshots/xx_town_hall/….json'), 'when, size, SHA-256'],
			['Decode', 'CSV, and GeoJSON', '3 rows, and 2'],
			['Write the tables', `${own('HOUSE_NM')} and ${own('title')} keep their names`, '2 tables'],
		] },
		gap: { short: 'the empty cell stays empty', steps: [
			['Keep the bytes', 'both lists', 'as served'],
			['Decode the Town Hall', c('3,OLD MILL,,41,HAUNTED,…'), `${own('GHOST_CT')} is empty`],
			['Decode the Society', c('The Old Mill,letters/old-mill.pdf,1987'), 'an address, as text'],
		] },
		typo: { short: 'a 2nd version, beside the 1st', steps: [
			['Keep the bytes', 'Tuesday’s 177, beside Monday’s 175', '2 versions'],
			['Note the fetch', 'the new record names the one before it', 'a history'],
			['Check', '3 rows, and 3 last time', 'not suspiciously small'],
			['Replace the table', `${own('GHOST_CT')} of house 2: 13, now 1300`, '1 table of 3'],
		] },
	},
	store: {
		twins: { short: 'all of it, in 1 commit', steps: [
			['Compare', 'with what is public already', 'nothing is there'],
			['Send', '2 raw files, 2 tables, 2 snapshots', '1 commit'],
			['See', 'a reader has all of it, or none', 'never half'],
		] },
		gap: { short: 'the address, not the letter', steps: [
			['Send', 'the 2 lists', '1 commit'],
			['The letter', 'only its address is in a table', 'no copy is made'],
		] },
		typo: { short: '1 table replaced', steps: [
			['Compare', 'the SHA-256 of each file', '2 sources are the same'],
			['Send', '1 raw file and 1 snapshot more, 1 table replaced', '1 commit'],
			['Collide', 'if somebody else committed first', 'refused, and planned again'],
		] },
	},
	errata: {
		twins: { short: 'none: either may be right', steps: [
			['Compare', '3 ghosts here, 13 there', 'they disagree'],
			['Judge', 'to disagree is not to be wrong', 'no erratum, both stay'],
		] },
		gap: { short: 'none: empty is not wrong', steps: [
			['Look', `${own('GHOST_CT')} is empty`, 'nothing to correct'],
			['Leave it', 'a gap is for a polyfill', 'no erratum'],
		] },
		typo: { short: '1300 is noted as 13', steps: [
			['Write a note', `house 2, ${own('GHOST_CT')}: 13, “two zeros too many”`, '1 row, with its author'],
			['Guard it', 'only while the list says 1300', 'it does'],
			['Lay it over a copy', '1300, now 13', 'their list is untouched'],
		] },
	},
	map: {
		twins: { short: '2 wordings, 1 vocabulary', steps: [
			['Rename', `${own('GHOST_CT')} 3`, `${shared('ghosts')} 3`],
			['Convert', `${own('HT_FT')} 30, times 0.3048`, `${shared('height_m')} 9.1`],
			['Read a sentence', `${own('about')} “13 ghosts, best seen…”`, `${shared('ghosts')} 13`],
		] },
		gap: { short: 'a gap, with its reason', steps: [
			['Convert', `${own('HT_FT')} 41, times 0.3048`, `${shared('height_m')} 12.5`],
			['Look', `${own('GHOST_CT')} is empty`, `${shared('ghosts')} not asked`],
			['Link', `${own('letter')} is the address of a document`, 'kept for a polyfill'],
		] },
		typo: { short: 'both numbers are stated', steps: [
			['Compare', 'the same columns as on Monday', 'the mapping still fits'],
			['Rename', `${own('GHOST_CT')} 1300`, `${shared('ghosts')} 1300, stated`],
			['Add the erratum', 'house 2: 13', `${shared('ghosts')} 13, corrected`],
		] },
	},
	match: {
		twins: { short: '2 records, 1 house', steps: [
			['Measure', 'between the two positions', '11 m, near enough'],
			['Compare names', 'without “Haunted!”', 'Raven Hall, twice'],
			['Join', 'the id of the first record is used', 'house 1'],
		] },
		gap: { short: 'the letter is about house 3', steps: [
			['Measure', 'the Ghost Society gives no position', 'not possible'],
			['Compare names', '“The Old Mill” and “OLD MILL”', 'they agree'],
			['Join', 'as a mention, the weakest evidence', 'house 3'],
		] },
		typo: { short: 'not run', steps: [
			['Compare', 'name, position and key of house 2', 'not changed'],
			['Skip', 'who is who is as it was on Monday', '0 pairs compared'],
		] },
	},
	polyfill: {
		twins: { short: 'nothing is missing', steps: [
			['Look for a gap', `${shared('ghosts')} is stated twice`, 'none'],
			['Stop', 'a polyfill never replaces what is stated', 'budget 0'],
		] },
		gap: { short: 'found, with a budget of 3', steps: [
			['Try the lists', 'budget 0', 'no number'],
			['Fetch the letter', 'budget 3, for a scan', '1 PDF'],
			['Read page 2', '“We counted <mark>seven</mark> on the stairs.”', `${shared('ghosts')} 7, 0.94 sure`],
			['Ask an AI model', 'budget 6', 'not needed'],
		] },
		typo: { short: 'wrong, but not missing', steps: [
			['Look for a gap', `${shared('ghosts')} has a value`, 'none'],
			['Stop', 'a wrong value is for an erratum', 'budget 0'],
		] },
	},
	ripple: {
		twins: { short: 'the first run: all of it', steps: [
			['Compare', 'nothing was made before', 'all is new'],
			['Make', 'statements, then matches, then houses', 'in that order'],
			['Publish', 'everything together', '1 commit'],
		] },
		gap: { short: '1 new statement', steps: [
			['Add', 'what the letter says of house 3', '1 statement'],
			['Match', 'no name or position is new', 'skipped'],
			['Make again', 'the houses of one map area', 'Acme County'],
			['Publish', 'what changed', '1 commit'],
		] },
		typo: { short: '1 list, 1 map area', steps: [
			['Make again', 'the statements of the Town Hall', '1 list of 3'],
			['Match', 'no name or position is new', 'skipped'],
			['Make again', 'the houses of one map area', 'Acme County'],
			['Publish', 'what changed', '1 commit'],
		] },
	},
	api: {
		twins: { short: '3, and also 13', steps: [
			['Find', 'house 1', '2 numbers of ghosts'],
			['Choose', 'a column goes before a sentence', '3, by the Town Hall'],
			['Tell the rest', 'what else was said', '13, by the Tourist Board'],
		] },
		gap: { short: 'first a gap, then 7', steps: [
			['The first question', 'no budget', 'not asked; it would take 3'],
			['The second', c('budget: 3'), '7, from a letter'],
			['The next caller', 'no budget', '7, already there'],
		] },
		typo: { short: '13, and also 1300', steps: [
			['Find', 'house 2', '2 numbers of ghosts'],
			['Choose', 'a correction goes before a statement', '13, by a named person'],
			['Tell the rest', 'what else was said', '1300, by the Town Hall'],
		] },
	},
};
