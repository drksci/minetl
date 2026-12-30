import python from '@shikijs/langs/python';

// The colours of code, on the page's own white or black. One idea has one colour: pink is the language's word, blue a name
// that is called or a key, green a text, violet a number, orange a type. All of them read clearly at the size of code.
const INK = {
	light: { ink: '#1d1d1f', word: '#d6006c', name: '#0066cc', text: '#00803a', number: '#7b2ff2', type: '#b34700', quiet: '#75757a', page: '#ffffff' },
	dark: { ink: '#f5f5f7', word: '#ff6eb0', name: '#5cb3ff', text: '#5fe08a', number: '#c79bff', type: '#ffb04d', quiet: '#98989d', page: '#000000' },
};
const SCOPES = {
	quiet: ['comment', 'punctuation.definition.comment', 'string.quoted.docstring', 'string.quoted.docstring punctuation'],
	text: ['string', 'punctuation.definition.string', 'string.unquoted.plain.out.yaml'],
	number: ['constant.numeric', 'constant.language', 'constant.character.escape', 'constant.other', 'storage.type.format'],
	word: ['keyword', 'storage', 'storage.type.function', 'storage.type.class', 'variable.language', 'keyword.other.sql', 'string keyword.other.sql', 'keyword.operator.expression', 'entity.name.function.directive'],
	name: ['entity.name.function', 'support.function', 'meta.function-call.generic', 'support.type.property-name', 'support.type.property-name punctuation', 'entity.name.tag', 'entity.name.tag.yaml', 'entity.name.command', 'variable.graphql', 'variable.other.constant'],
	type: ['entity.name.type', 'entity.name.class', 'support.type', 'support.class', 'entity.other.inherited-class', 'variable.parameter', 'variable.parameter.function-call', 'support.type.graphql'],
	ink: ['string.unquoted.argument', 'keyword.operator', 'punctuation', 'meta.embedded', 'meta.fstring variable', 'meta.format.brace', 'constant.character.format.placeholder', 'keyword.operator.assignment', 'keyword.operator.sql', 'string.quoted meta.function-call'],
};
const theme = (type) => {
	const { page, ...ink } = INK[type];
	return {
		name: `minetl-${type}`,
		type,
		colors: { 'editor.background': page, 'editor.foreground': ink.ink },
		tokenColors: Object.entries(SCOPES).map(([name, scope]) => ({ scope, settings: { foreground: ink[name] } })),
	};
};
export const THEMES = [theme('dark'), theme('light')];

/** Python, with the SQL inside its long texts coloured as SQL: the grammar takes such a line whole, so its words are named within that match. */
const SQL = { match: '\\b(SELECT|DISTINCT|FROM|JOIN|ON|USING|WHERE|IS|NOT|NULL|AND|OR|ILIKE|GROUP|ORDER|BY|ALL|UNION|AS|DESC|LIMIT)\\b', name: 'keyword.other.sql' };
const LINE = 'fstring-multi-core';
const withSql = ({ repository, ...grammar }) => {
	if (!repository[LINE]) throw new Error(`the Python grammar has no ${LINE}`);
	return { ...grammar, name: 'pysql', aliases: [], repository: { ...repository, [LINE]: { ...repository[LINE], captures: { 1: { patterns: [SQL] } } } } };
};
export const PYTHON = python.map((grammar) => (grammar.name === 'python' ? withSql(grammar) : grammar));
