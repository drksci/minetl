// An example, as its page shows it: the command, what it printed, and the code in Starlight's own tabs. The page holds none of it.
// A program is divided by `# %% Title` lines (the cell marks that VS Code and Jupyter read); the comment under one explains it.
import { REPO } from './pages.mjs';

const RAW = REPO.replace('github.com', 'raw.githubusercontent.com');
/** Those that need the code of minetl beside them. */
const CLONED = new Set(['sync']);
const DATE = '29 December 2026';
const COMMIT = '66979a5';
/** What each took, alone, over a home connection. */
export const TIMES = { nearest: '10 s', search: '50 s', trace: '30 s', disagree: '15 s', gaps: '5 s', registers: '20 s', copper: '20 s', export: '15 s', cite: '10 s', sync: '15 s' };

const block = (language, code, title = '') => [`\`\`\`${language}${title ? ` title="${title}"` : ''}`, code, '```', ''].join('\n');

/** The program in its parts, each with its explanation before it. */
function cells(name, code) {
	const [first, ...rest] = code.split(/^# %% /m);
	if (!rest.length) return block('python', code, `${name}.py`);
	const parts = rest.map((part, i) => {
		const [title, ...lines] = part.trim().split('\n');
		const end = lines.findIndex((line) => !line.startsWith('# '));
		return [`**${i + 1}. ${title}.** ${lines.slice(0, end).map((line) => line.slice(2)).join(' ')}`, '', block('python', lines.slice(end).join('\n').trim())].join('\n');
	});
	return [block('python', first.trim(), `${name}.py`), ...parts].join('\n');
}

export function example(name, read, exists) {
	const code = read(`examples/${name}.py`).trim();
	const cloned = CLONED.has(name);
	const command = cloned ? `git clone --depth 1 ${REPO} && cd minetl\nuv run examples/${name}.py` : `uv run ${RAW}/main/examples/${name}.py`;
	const query = `examples/${name}.graphql`;
	const python = cells(name, code);
	return [
		block('sh', command),
		`Needs only [uv](https://docs.astral.sh/uv/), and takes about ${TIMES[name]}. It printed, on ${DATE}${cloned ? '' : ` ([data](https://huggingface.co/datasets/drksci/minetl-facets/tree/${COMMIT}) of that day)`}:`,
		'',
		block('text', read(`examples/${name}.txt`).trimEnd(), 'Output'),
		'## Code',
		'',
		`The whole program: [\`examples/${name}.py\`](${REPO}/blob/main/examples/${name}.py).`,
		'',
		...(exists(query)
			? [
					'<Tabs syncKey="language">',
					'<TabItem label="Python" icon="seti:python">',
					'',
					python,
					'</TabItem>',
					'<TabItem label="GraphQL" icon="seti:graphql">',
					'',
					':::caution[Draft]',
					`The same question to the [API](/minetl/guide/api/), which is designed and not built. Use the Python version today.`,
					':::',
					'',
					block('graphql', read(query).trim(), `${name}.graphql`),
					'</TabItem>',
					'</Tabs>',
				]
			: [python]),
	].join('\n');
}
