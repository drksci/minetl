// Where each document is on the site. Every Markdown file under docs/ has a page; what is not a document (code, settings,
// a proposal under way) is linked to on GitHub.

export const SITE = 'https://drksci.github.io';
export const BASE = '/minetl';
export const REPO = 'https://github.com/drksci/minetl';

/** Folders of docs/ -> part of the site. The first that fits is taken; a new file needs no line here. */
export const PARTS = [
	{ from: 'docs/minetl/rebuild/adr/', to: 'decisions' },
	{ from: 'docs/minetl/rebuild/', to: 'design' },
	{ from: 'docs/minetl/', to: 'current-pipeline' },
	{ from: 'docs/research/', to: 'studies' },
	{ from: 'docs/ontology-proposed/', to: 'studies' },
	{ from: 'docs/', to: 'records' },
];

/** `docs/guide/<file>.md`, in the order of the menu. */
export const GUIDE = [
	{ file: 'concepts', section: 'start' },
	{ file: 'using-the-data', section: 'start' },
	{ file: 'sources', section: 'start' },
	{ file: 'architecture', section: 'works' },
	{ file: 'source-layer', section: 'works' },
	{ file: 'connectors', section: 'works' },
	{ file: 'fetching', section: 'works' },
	{ file: 'checks', section: 'works' },
	{ file: 'publishing', section: 'works' },
	{ file: 'running', section: 'works' },
	{ file: 'data-model', section: 'works' },
	{ file: 'policies', section: 'works' },
	{ file: 'settings', section: 'reference' },
	{ file: 'commands', section: 'reference' },
	{ file: 'adding-a-source', section: 'part' },
	{ file: 'corrections', section: 'part' },
	{ file: 'roadmap', section: 'part' },
];

export const section = (/** @type {string} */ name) =>
	GUIDE.filter((p) => p.section === name).map((p) => ({ slug: `guide/${p.file}` }));
