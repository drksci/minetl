// The one list of what is published and where. A file that is not here is linked to on GitHub.

export const SITE = 'https://drksci.github.io';
export const BASE = '/minetl';
export const REPO = 'https://github.com/drksci/minetl';

/** `docs/guide/<file>.md`, in the order of the menu. */
export const GUIDE = [
	{ file: 'concepts', section: 'start' },
	{ file: 'using-the-data', section: 'start' },
	{ file: 'sources', section: 'start' },
	{ file: 'architecture', section: 'works' },
	{ file: 'source-layer', section: 'works' },
	{ file: 'connectors', section: 'works' },
	{ file: 'running', section: 'works' },
	{ file: 'data-model', section: 'works' },
	{ file: 'adding-a-source', section: 'part' },
	{ file: 'corrections', section: 'part' },
	{ file: 'roadmap', section: 'part' },
];

export const section = (/** @type {string} */ name) =>
	GUIDE.filter((p) => p.section === name).map((p) => ({ slug: `guide/${p.file}` }));
