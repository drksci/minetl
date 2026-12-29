// A program of `examples/`, as its page shows it: the command, what it printed, and the code. The page holds none of the three.
import { REPO } from './pages.mjs';

const RAW = REPO.replace('github.com', 'raw.githubusercontent.com');
/** Those that need the code of minetl beside them. */
const CLONED = new Set(['sync']);
export const DATE = '29 December 2026';

export function example(name, read) {
	const code = read(`examples/${name}.py`).trim();
	const printed = read(`examples/${name}.txt`).trimEnd();
	const command = CLONED.has(name)
		? `git clone --depth 1 ${REPO} && cd minetl\nuv run examples/${name}.py`
		: `uv run ${RAW}/main/examples/${name}.py`;
	return [
		'```sh', command, '```', '',
		`It printed, on ${DATE}:`, '',
		'```text', printed, '```', '',
		'## Code', '',
		`[\`examples/${name}.py\`](${REPO}/blob/main/examples/${name}.py)`, '',
		'```python', code, '```',
	].join('\n');
}
