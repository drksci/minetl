// What is on the site: the guide, and nothing else. The repository's working papers (plans, records, requirements, decisions, the
// pipeline that is being replaced) are for whoever works on it, and stay there.

export const SITE = 'https://drksci.github.io';
export const BASE = '/minetl';
export const REPO = 'https://github.com/drksci/minetl';

/** `docs/guide/<file>.md`, in the order of the menu. */
export const GUIDE = [
	{ file: 'concepts', section: 'start' },
	{ file: 'cases', section: 'start' },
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

export const BADGE = /** @type {const} */ ({ text: 'Draft', variant: 'caution' });

export const section = (/** @type {string} */ name) =>
	GUIDE.filter((p) => p.section === name).map((p) => ({ slug: `guide/${p.file}`, ...(p.draft ? { badge: BADGE } : {}) }));
