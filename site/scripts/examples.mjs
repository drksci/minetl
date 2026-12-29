// The example program, as a page shows it: the command, what it printed, and the code. The page holds none of it.
// The program is divided by `# %% Title` lines (the cell marks that VS Code and Jupyter read); the comment under one explains it.
import { REPO } from './pages.mjs';

const block = (language, code, title = '') => [`\`\`\`${language}${title ? ` title="${title}"` : ''}`, code, '```', ''].join('\n');

/** The program in its parts, each with its explanation before it. */
export function example(name, read) {
	const [first, ...rest] = read(`examples/${name}.py`).trim().split(/^# %% /m);
	const parts = rest.map((part, i) => {
		const [title, ...lines] = part.trim().split('\n');
		const end = lines.findIndex((line) => !line.startsWith('# '));
		return [`**${i + 1}. ${title}.** ${lines.slice(0, end).map((line) => line.slice(2)).join(' ')}`, '', block('python', lines.slice(end).join('\n').trim())].join('\n');
	});
	return [`The whole program: [\`examples/${name}.py\`](${REPO}/blob/main/examples/${name}.py).`, '', block('python', first.trim(), `${name}.py`), ...parts].join('\n');
}

/** What the program printed the first time. */
export const output = (name, read) => block('text', read(`examples/${name}.txt`).trimEnd(), 'Output');
