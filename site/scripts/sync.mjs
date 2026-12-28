// Makes the site's pages from the repository's own files: the guide, the requirements in force and the decision records.
// Nothing it writes is committed. A page is changed in docs/ or openspec/, never here.
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, posix, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { BASE, GUIDE, REPO } from './pages.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const CONTENT = join(ROOT, 'site', 'src', 'content', 'docs');
const DATA = join(ROOT, 'site', 'src', 'generated');
const ADR = 'docs/minetl/rebuild/adr';
const SPECS = 'openspec/specs';
const CHANGES = 'openspec/changes';

const read = (path) => readFileSync(join(ROOT, path), 'utf8');
const folders = (path) => readdirSync(join(ROOT, path), { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name);

/** Repository file -> page of the site. */
const pages = new Map([['README.md', ''], ['docs/guide/README.md', '']]);
for (const { file } of GUIDE) pages.set(`docs/guide/${file}.md`, `guide/${file}`);
for (const name of folders(SPECS)) pages.set(`${SPECS}/${name}/spec.md`, `requirements/${name}`);
for (const file of readdirSync(join(ROOT, ADR)).filter((f) => /^\d{4}-.*\.md$/.test(f)).sort())
	pages.set(`${ADR}/${file}`, `decisions/${basename(file, '.md')}`);

/** A link of a repository file, as the site has it: a page here, or the file on GitHub. */
function linked(from, target) {
	if (/^(https?:|mailto:|#)/.test(target)) return target;
	const [path, anchor] = target.split('#');
	const to = posix.normalize(posix.join(posix.dirname(from), path)).replace(/\/$/, '');
	const hash = anchor ? `#${anchor}` : '';
	if (pages.has(to)) return `${BASE}/${pages.get(to)}/`.replace(/\/+$/, '/') + hash;
	if (!existsSync(join(ROOT, to))) throw new Error(`${from}: ${target} leads nowhere`);
	return `${REPO}/${statSync(join(ROOT, to)).isDirectory() ? 'tree' : 'blob'}/main/${to}${hash}`;
}

/** The text outside code, changed; code stays as it is. */
const outsideCode = (text, change) =>
	text.split(/(^```[\s\S]*?^```$)/m).map((part, i) => (i % 2 ? part : change(part))).join('');

const plain = (text) => text.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[*`]|\b_|_\b/g, '').replace(/\s+/g, ' ').trim();

function page(from, { title, append = '', change = (text) => text, ...more } = {}) {
	const text = read(from);
	const heading = /^# (.+)$/m.exec(text);
	if (!heading) throw new Error(`${from} has no title`);
	const own = text.slice(heading.index + heading[0].length);
	const body = change(own) + append;
	const first = /^\s*(?:#+ .*\s+)*([^#`<|>\-\s][\s\S]*?)\n\s*\n/.exec(own);
	const about = first ? plain(first[1]) : '';
	const front = {
		title: title ?? plain(heading[1]),
		description: about.length > 180 ? `${about.slice(0, 177).replace(/\s\S*$/, '')}…` : about,
		editUrl: `${REPO}/edit/main/${from}`,
		...more,
	};
	const out = join(CONTENT, `${pages.get(from)}.md${front.mdx ? 'x' : ''}`);
	delete front.mdx;
	const links = (part) => part.replace(/\]\(([^)\s]+)\)/g, (_, target) => `](${linked(from, target)})`);
	const yaml = Object.entries(front).map(([key, value]) => `${key}: ${JSON.stringify(value)}`).join('\n');
	mkdirSync(dirname(out), { recursive: true });
	writeFileSync(out, `---\n${yaml}\n---\n${outsideCode(body, links)}`);
}

/** The rows of the list of sources that `minetl.runner.guide` wrote, for the page that searches them. */
function sources() {
	const text = read('docs/guide/sources.md');
	const rows = [];
	for (const [, country, table] of text.matchAll(/<summary><b>(.+?)<\/b>.*?<\/summary>([\s\S]*?)<\/details>/g))
		for (const line of table.split('\n').filter((l) => /<br>`/.test(l))) {
			const [name, publisher, connector, state, licence] = line.slice(2, -2).split(/ (?<!\\)\| /).map((c) => c.replaceAll('\\|', '|'));
			const [, title, id] = /^(.*)<br>`(.+)`$/.exec(name);
			rows.push({ id, title, publisher, country, connector: plain(connector), state, licence });
		}
	const said = Number(/\*\*(\d+) sources\*\*/.exec(text)?.[1]);
	const known = new Set([...read('docs/guide/connectors.md').matchAll(/^### `(.+)`$/gm)].map((m) => m[1]));
	const unknown = rows.filter((r) => r.connector !== '-' && !known.has(r.connector));
	if (unknown.length) throw new Error(`no such connector: ${unknown.map((r) => r.connector)}`);
	if (rows.length !== said) throw new Error(`docs/guide/sources.md says ${said} sources, and ${rows.length} were read from it`);
	return rows;
}

/** How far each open change is, from the boxes of its tasks. */
function openChanges() {
	const rows = folders(CHANGES)
		.filter((name) => name !== 'archive' && existsSync(join(ROOT, CHANGES, name, 'tasks.md')))
		.map((name) => {
			const tasks = [...read(`${CHANGES}/${name}/tasks.md`).matchAll(/^\s*- \[([ x])\]/gim)];
			const done = tasks.filter((t) => t[1] !== ' ').length;
			return `| [\`${name}\`](${REPO}/tree/main/${CHANGES}/${name}) | ${done} of ${tasks.length} |`;
		});
	const finished = folders(`${CHANGES}/archive`).length;
	return `\n## Open changes\n\nRead from OpenSpec when this page was built. ${finished} changes are finished and archived. A change with work done can still
be on hold: the table at the top says which step it waits for.\n\n| Change | Tasks done |\n|---|---|\n${rows.join('\n')}\n`;
}

for (const name of ['guide', 'requirements', 'decisions']) rmSync(join(CONTENT, name), { recursive: true, force: true });
mkdirSync(DATA, { recursive: true });
const found = sources();
writeFileSync(join(DATA, 'sources.json'), JSON.stringify(found));

for (const { file } of GUIDE) {
	const from = `docs/guide/${file}.md`;
	if (file === 'sources') {
		// the countries' tables are one table here, with search
		const change = (text) =>
			`\nimport Finder from '../../../components/Finder.astro';\n${text
				.replace(/<!--[\s\S]*?-->/g, '')
				.replace(/<details>[\s\S]*<\/details>/, '## Find a source\n\n<Finder />')}`;
		page(from, { mdx: true, change, tableOfContents: false });
	} else page(from, { change: (text) => text.replace(/<!--[\s\S]*?-->/g, ''), append: file === 'roadmap' ? openChanges() : '' });
}
const words = (name) => name[0].toUpperCase() + name.slice(1).replaceAll('-', ' ');
for (const name of folders(SPECS)) page(`${SPECS}/${name}/spec.md`, { title: words(name) });
for (const [from, to] of pages)
	if (to.startsWith('decisions/')) {
		const [, number, title] = /^# ADR (\d+): (.+)$/m.exec(read(from));
		page(from, { title: plain(title), sidebar: { label: `${Number(number)}. ${plain(title)}`, order: Number(number) } });
	}
console.log(`${pages.size - 2} pages and ${found.length} sources, from ${relative(process.cwd(), ROOT) || '.'}`);
