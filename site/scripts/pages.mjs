// What is on the site: the guide, and nothing else.

export const SITE = 'https://drksci.github.io';
export const BASE = '/minetl';
export const REPO = 'https://github.com/drksci/minetl';

/** A section of the menu. Its name leads to its overview; `pages` are `docs/guide/<page>.md`, in the order of the menu.
 * What is a draft as a whole says so once, at its name. */
export const SECTIONS = [
	{ label: 'Start', pages: ['quickstart', 'why', 'how', 'concepts', 'architecture'] },
	{ label: 'Data', overview: 'data', pages: ['columns', 'coverage', 'questions'] },
	{
		label: 'Examples',
		overview: 'examples',
		pages: ['nearest', 'search', 'trace', 'registers', 'copper', 'disagree', 'gaps', 'export', 'cite', 'sync'].map((p) => `examples/${p}`),
	},
	{ label: 'Source', overview: 'source', pages: ['pull', 'read', 'write', 'errata'] },
	{ label: 'Unify', overview: 'unify', draft: true, pages: ['unify/read', 'ontology', 'map', 'match', 'polyfill', 'unify/write', 'ripple'] },
	{ label: 'API', overview: 'api', draft: true, pages: ['api/read', 'api/write', 'cache'] },
	{ label: 'Operate', overview: 'operate', pages: ['runs', 'settings', 'cli'] },
	{ label: 'Extend', overview: 'extend', pages: ['catalogue', 'connectors', 'plugins'] },
	{ label: 'Reference', overview: 'reference', pages: ['principles', 'roadmap', 'glossary', 'contributing'] },
];
const DRAFTS = new Set(['errata']);

/** Every page of `docs/guide`, with its section. `contributing` is a file of the repository itself. */
export const GUIDE = SECTIONS.flatMap(({ label, overview, draft, pages }) =>
	[...(overview ? [overview] : []), ...pages]
		.filter((file) => file !== 'contributing')
		.map((file) => ({ file, section: label, isOverview: file === overview, draft: draft || DRAFTS.has(file) })),
);

const BADGE = /** @type {const} */ ({ text: 'Draft', variant: 'caution' });

/** The menu, as Starlight reads it. The first entry of a section is its overview, and is drawn as its name (Sidebar.astro). */
export const MENU = SECTIONS.map(({ label, overview, draft, pages }) => ({
	label,
	items: [
		overview ? { slug: `guide/${overview}`, ...(draft ? { badge: BADGE } : {}) } : { label: 'Start', link: '/' },
		...pages.map((file) => ({ slug: `guide/${file}`, ...(DRAFTS.has(file) ? { badge: BADGE } : {}) })),
	],
}));
