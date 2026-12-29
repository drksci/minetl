// What is on the site: the guide, and nothing else.

export const SITE = 'https://drksci.github.io';
export const BASE = '/minetl';
export const REPO = 'https://github.com/drksci/minetl';

/** `docs/guide/<file>.md`, in the order of the menu. */
export const GUIDE = [
	{ file: 'why', section: 'start' },
	{ file: 'how', section: 'start' },
	{ file: 'concepts', section: 'start' },
	{ file: 'architecture', section: 'start' },
	{ file: 'examples/gallery', section: 'examples' },
	{ file: 'examples/nearest', section: 'examples' },
	{ file: 'examples/trace', section: 'examples' },
	{ file: 'examples/disagree', section: 'examples' },
	{ file: 'examples/search', section: 'examples' },
	{ file: 'examples/gaps', section: 'examples' },
	{ file: 'examples/export', section: 'examples' },
	{ file: 'examples/sync', section: 'examples' },
	{ file: 'pull', section: 'source' },
	{ file: 'read', section: 'source' },
	{ file: 'write', section: 'source' },
	{ file: 'errata', section: 'source', draft: true },
	{ file: 'unify/read', section: 'unify', draft: true },
	{ file: 'ontology', section: 'unify', draft: true },
	{ file: 'map', section: 'unify', draft: true },
	{ file: 'match', section: 'unify', draft: true },
	{ file: 'polyfill', section: 'unify', draft: true },
	{ file: 'unify/write', section: 'unify', draft: true },
	{ file: 'ripple', section: 'unify', draft: true },
	{ file: 'data', section: 'api' },
	{ file: 'api/read', section: 'api', draft: true },
	{ file: 'api/write', section: 'api', draft: true },
	{ file: 'cache', section: 'api', draft: true },
	{ file: 'runs', section: 'operate' },
	{ file: 'settings', section: 'operate' },
	{ file: 'cli', section: 'operate' },
	{ file: 'catalogue', section: 'extend' },
	{ file: 'connectors', section: 'extend' },
	{ file: 'plugins', section: 'extend' },
	{ file: 'principles', section: 'reference' },
	{ file: 'roadmap', section: 'reference' },
	{ file: 'glossary', section: 'reference' },
];

export const BADGE = /** @type {const} */ ({ text: 'Draft', variant: 'caution' });

export const section = (/** @type {string} */ name) =>
	GUIDE.filter((p) => p.section === name).map((p) => ({ slug: `guide/${p.file}`, ...(p.draft ? { badge: BADGE } : {}) }));
