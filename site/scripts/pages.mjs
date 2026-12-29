// What is on the site: the guide, and nothing else.

export const SITE = 'https://drksci.github.io';
export const BASE = '/minetl';
export const REPO = 'https://github.com/drksci/minetl';

/** `docs/guide/<file>.md`, in the order of the menu. */
export const GUIDE = [
	{ file: 'concepts', section: 'start' },
	{ file: 'cases', section: 'start' },
	{ file: 'architecture', section: 'start' },
	{ file: 'sourcing', section: 'source' },
	{ file: 'read', section: 'source' },
	{ file: 'write', section: 'source' },
	{ file: 'ontology', section: 'unify', draft: true },
	{ file: 'mapping', section: 'unify', draft: true },
	{ file: 'matching', section: 'unify', draft: true },
	{ file: 'polyfill', section: 'unify', draft: true },
	{ file: 'corrections', section: 'unify' },
	{ file: 'data', section: 'serve' },
	{ file: 'api', section: 'serve', draft: true },
	{ file: 'caching', section: 'serve', draft: true },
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
