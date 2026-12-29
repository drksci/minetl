// Where each document is on the site. Every Markdown file under docs/ has a page, and so has every file of an open change,
// marked as a draft. What is not a document (code, settings) is linked to on GitHub.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const SITE = 'https://drksci.github.io';
export const BASE = '/minetl';
export const REPO = 'https://github.com/drksci/minetl';

/** Folders of docs/ -> part of the site. The first that fits is taken; a new file needs no line here. */
export const PARTS = [
	{ from: 'docs/minetl/rebuild/adr/', to: 'decisions' },
	{ from: 'docs/minetl/rebuild/', to: 'plans' },
	{ from: 'docs/minetl/', to: 'legacy' },
	{ from: 'docs/research/', to: 'studies' },
	{ from: 'docs/ontology-proposed/', to: 'studies' },
	{ from: 'docs/', to: 'records' },
];

/** `docs/guide/<file>.md`, in the order of the menu. */
export const GUIDE = [
	{ file: 'concepts', section: 'start' },
	{ file: 'data', section: 'start' },
	{ file: 'sources', section: 'start' },
	{ file: 'architecture', section: 'design' },
	{ file: 'pipeline', section: 'design' },
	{ file: 'loading', section: 'design' },
	{ file: 'policies', section: 'design' },
	{ file: 'unify', section: 'design', draft: true },
	{ file: 'fetching', section: 'design' },
	{ file: 'checks', section: 'design' },
	{ file: 'publishing', section: 'design' },
	{ file: 'schema', section: 'design' },
	{ file: 'principles', section: 'design' },
	{ file: 'cli', section: 'use' },
	{ file: 'runs', section: 'use' },
	{ file: 'settings', section: 'use' },
	{ file: 'corrections', section: 'use' },
	{ file: 'catalogue', section: 'extend' },
	{ file: 'connectors', section: 'extend' },
	{ file: 'plugins', section: 'extend' },
	{ file: 'roadmap', section: 'project' },
	{ file: 'glossary', section: 'project' },
];

/** Documents of docs/ that describe what is planned: a file, or the start of a path. */
export const PLANNED = [
	'docs/minetl/rebuild/PLAN.md',
	'docs/minetl/rebuild/SPRINTS.md',
	'docs/minetl/rebuild/CUTOVER.md',
	'docs/ontology-proposed/',
];

export const BADGE = /** @type {const} */ ({ text: 'Draft', variant: 'caution' });

export const section = (/** @type {string} */ name) =>
	GUIDE.filter((p) => p.section === name).map((p) => ({ slug: `guide/${p.file}`, ...(p.draft ? { badge: BADGE } : {}) }));

export const CHANGES = 'openspec/changes';
const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const ORDER = ['proposal', 'design', 'tasks'];
const place = (/** @type {string} */ file) => (ORDER.includes(file) ? ORDER.indexOf(file) : file.startsWith('specs/') ? 9 : 5);

/** `s2-first-publish` -> `First publish` */
export const heading = (/** @type {string} */ name) => {
	const words = name.replace(/^s\d+-/, '').replaceAll('-', ' ');
	return words[0].toUpperCase() + words.slice(1);
};

/** Every open change of OpenSpec: how far it is, and its files as pages. */
export const DRAFTS = readdirSync(join(ROOT, CHANGES))
	.filter((name) => name !== 'archive' && existsSync(join(ROOT, CHANGES, name, 'proposal.md')))
	.sort((a, b) => heading(a).localeCompare(heading(b)))
	.map((name) => {
		const top = readFileSync(join(ROOT, CHANGES, name, 'proposal.md'), 'utf8').split('\n').slice(0, 12).join(' ');
		const state = /\bon hold\b/i.test(top) ? 'on hold' : /\bapproved by the\b/i.test(top) ? 'approved, and not finished' : 'proposed';
		const files = readdirSync(join(ROOT, CHANGES, name), { recursive: true })
			.map(String)
			.filter((f) => f.endsWith('.md'))
			.map((f) => f.slice(0, -3))
			.sort((a, b) => place(a) - place(b) || a.localeCompare(b))
			.map((file) => {
				const of = /^specs\/(.+)\/spec$/.exec(file)?.[1];
				return {
					from: `${CHANGES}/${name}/${file}.md`,
					slug: `drafts/${name}/${of ? `requirements-${of}` : file}`,
					label: of ? `Requirements: ${heading(of).toLowerCase()}` : heading(file),
				};
			});
		return { name, title: heading(name), state, files };
	});

/** The menu of the drafts: a group for each change. */
export const drafts = () =>
	DRAFTS.map(({ title, files }) => ({
		label: title,
		collapsed: true,
		badge: BADGE,
		items: files.map(({ slug, label }) => ({ slug, label })),
	}));
