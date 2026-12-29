// Where each document is on the site. Every Markdown file under docs/ has a page; what is not a document (code, settings,
// a proposal under way) is linked to on GitHub.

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
	{ file: 'unify', section: 'design' },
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

export const section = (/** @type {string} */ name) =>
	GUIDE.filter((p) => p.section === name).map((p) => ({ slug: `guide/${p.file}` }));
