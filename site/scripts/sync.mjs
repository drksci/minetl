// Makes the site's pages from the repository's own files: every document of docs/, the requirements in force and the open changes.
// Nothing it writes is committed. A page is changed in docs/ or openspec/, never here.
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, posix } from 'node:path';
import { fileURLToPath } from 'node:url';
import { draw } from './draw.mjs';
import { BADGE, BASE, CHANGES, DRAFTS, GUIDE, PARTS, PLANNED, REPO, SITE, heading } from './pages.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const CONTENT = join(ROOT, 'site', 'src', 'content', 'docs');
const DATA = join(ROOT, 'site', 'src', 'generated');
const SPECS = 'openspec/specs';
const FROZEN = `:::note[The current pipeline]
This is about the pipeline that feeds the live site. It is frozen, and is deleted when the [rebuild](${BASE}/guide/roadmap/) takes over.
:::`;
const draft = (state) => `:::caution[Draft]
This describes work that is ${state}. It can change, and it does not say what minetl does today.
The [roadmap](${BASE}/guide/roadmap/) shows how far it is.
:::`;

const read = (path) => readFileSync(join(ROOT, path), 'utf8');
const folders = (path) => readdirSync(join(ROOT, path), { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name);

/** Repository file -> page of the site. The two indexes are the front page and its menu. */
const pages = new Map([['README.md', ''], ['docs/README.md', ''], ['docs/guide/README.md', ''], ['CONTRIBUTING.md', 'guide/contributing']]);
for (const { file } of GUIDE) pages.set(`docs/guide/${file}.md`, `guide/${file}`);
for (const name of folders(SPECS)) pages.set(`${SPECS}/${name}/spec.md`, `requirements/${name}`);
for (const { name, files } of DRAFTS) {
	for (const { from, slug } of files) pages.set(from, slug);
	pages.set(`${CHANGES}/${name}`, `drafts/${name}/proposal`); // the folder
}
const documents = readdirSync(join(ROOT, 'docs'), { recursive: true }).filter((f) => f.endsWith('.md')).map((f) => `docs/${f}`).sort();
for (const file of documents.filter((f) => !pages.has(f))) {
	const part = PARTS.find(({ from }) => file.startsWith(from) && !file.startsWith('docs/guide/'));
	if (!part) throw new Error(`${file} is not in the menu: add it to GUIDE in site/scripts/pages.mjs`);
	const name = basename(file, '.md').toLowerCase();
	const to = `${part.to}/${name === 'readme' ? 'overview' : name}`;
	if ([...pages.values()].includes(to)) throw new Error(`${file}: another document is already at ${to}`);
	pages.set(file, to);
}

/** A link of a repository file, as the site has it: a page here, or the file on GitHub. Nothing for one that leads nowhere. */
function linked(from, target) {
	if (/^(https?:|mailto:|#)/.test(target) || target.startsWith(`${BASE}/`)) return target;
	const [path, anchor] = target.split('#');
	const to = posix.normalize(posix.join(posix.dirname(from), path)).replace(/\/$/, '');
	const hash = anchor ? `#${anchor}` : '';
	if (pages.has(to)) return `${BASE}/${pages.get(to)}/`.replace(/\/+$/, '/') + hash;
	if (to === CHANGES) return `${BASE}/guide/roadmap/#open-changes`;
	if (to === 'docs/minetl/rebuild/adr') return `${BASE}/decisions/0001-landing-outside-the-engine/`;
	if (!existsSync(join(ROOT, to))) return undefined;
	return `${REPO}/${statSync(join(ROOT, to)).isDirectory() ? 'tree' : 'blob'}/main/${to}${hash}`;
}

/** The text outside code, changed; code stays as it is. */
const outsideCode = (text, change) =>
	text.split(/(^[ \t]*```[\s\S]*?^[ \t]*```[ \t]*$)/m).map((block, i) =>
		i % 2 ? block : block.split(/((?<!`)(?:`(?!`)(?:[^`\n]|\n(?!\s*\n))+`|``(?:[^\n])+?``)(?!`))/).map((part, k) => (k % 2 ? part : change(part))).join(''),
	).join('');

const TAGS = 'a|b|i|em|strong|br|details|summary|sub|sup|kbd|p|div|span|img|table|tr|td|th|h[1-6]|Finder';
const gone = [];

/** `<source>` in a sentence is a word, not a tag. */
const words = (text) => text.replace(new RegExp(`<(?!/?(?:${TAGS})\\b|!--|https?:)`, 'g'), '&lt;');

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
	const links = (part) =>
		part.replace(/\]\(([^)\s]+)\)/g, (_, target) => {
			const to = linked(from, target);
			if (to) return `](${to})`;
			gone.push(`${from}: ${target}`);
			return `](${REPO}/commits/main/${posix.normalize(posix.join(posix.dirname(from), target))})`; // its history
		});
	const drawn = (md) =>
		md.replace(/^```mermaid\n([\s\S]*?)^```$/gm, (_, drawing, at) => draw(drawing, plain(md.slice(0, at).match(/^#+ .+$/gm)?.at(-1)?.replace(/^#+ /, '') ?? front.title)));
	const yaml = Object.entries(front).map(([key, value]) => `${key}: ${JSON.stringify(value)}`).join('\n');
	mkdirSync(dirname(out), { recursive: true });
	writeFileSync(out, `---\n${yaml}\n---\n${drawn(outsideCode(body, (part) => links(words(part))))}`);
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
	const rows = DRAFTS
		.map(({ name }) => {
			const file = `${CHANGES}/${name}/tasks.md`;
			const tasks = [...(existsSync(join(ROOT, file)) ? read(file) : '').matchAll(/^\s*- \[([ x])\]/gim)];
			const done = tasks.filter((t) => t[1] !== ' ').length;
			const { title, state } = DRAFTS.find((d) => d.name === name);
			return `| [${title}](../../${CHANGES}/${name}) | ${state} | ${done} of ${tasks.length} |`;
		});
	const finished = folders(`${CHANGES}/archive`).length;
	return `\n## Open changes\n\nRead from OpenSpec when this page was built. ${finished} changes are finished and archived. A change with work done can still
be on hold: the table at the top says which step it waits for.\n\n| Change | State | Tasks done |\n|---|---|---|\n${rows.join('\n')}\n`;
}

for (const name of ['guide', 'requirements', 'drafts', ...PARTS.map((p) => p.to)]) rmSync(join(CONTENT, name), { recursive: true, force: true });
mkdirSync(DATA, { recursive: true });
const found = sources();
writeFileSync(join(DATA, 'sources.json'), JSON.stringify(found));

for (const { file, draft: isDraft } of GUIDE) {
	const from = `docs/guide/${file}.md`;
	if (file === 'sources') {
		// the countries' tables are one table here, with search
		const change = (text) =>
			`\nimport Finder from '../../../components/Finder.astro';\n${text
				.replace(/<!--[\s\S]*?-->/g, '')
				.replace(/<details>[\s\S]*<\/details>/, '## Find a source\n\n<Finder />')}`;
		page(from, { mdx: true, change, tableOfContents: false });
	} else {
		// the first lines of a draft say what it waits for
		const marked = (text) => text.replace(/^\s*((?:> .*\n)+)/, (_, said) => `\n:::caution[Draft]\n${said.replace(/^> /gm, '')}:::\n`);
		const change = (text) => (isDraft ? marked(text) : text).replace(/<!--[\s\S]*?-->/g, '');
		page(from, { change, append: file === 'roadmap' ? openChanges() : '' });
	}
}
page('CONTRIBUTING.md');
for (const name of folders(SPECS)) page(`${SPECS}/${name}/spec.md`, { title: heading(name) });
for (const file of documents) {
	const to = pages.get(file);
	if (!to || to.startsWith('guide/')) continue;
	const adr = /^# ADR (\d+): (.+)$/m.exec(read(file));
	if (adr) page(file, { title: plain(adr[2]), sidebar: { label: `${Number(adr[1])}. ${plain(adr[2])}`, order: Number(adr[1]) } });
	else if (to.startsWith('legacy/')) page(file, { change: (text) => `\n${FROZEN}\n${text}` });
	else if (PLANNED.some((planned) => file.startsWith(planned))) page(file, { sidebar: { badge: BADGE }, change: (text) => `\n${draft('planned')}\n${text}` });
	else page(file, to.endsWith('/overview') ? { sidebar: { order: 0 } } : {});
}

for (const { title, state, files } of DRAFTS)
	for (const { from, label } of files) page(from, { title: `${title}: ${label[0].toLowerCase()}${label.slice(1)}`, change: (text) => `\n${draft(state)}\n${text}` });

// the front page on GitHub leads here, so what it leads to has to be here
const slugs = new Set([...pages.values(), 'llms.txt']);
for (const [link, slug] of read('README.md').matchAll(new RegExp(`${SITE}${BASE}/([^)"\\s#]*)`, 'g')))
	if (!slugs.has(slug.replace(/\/$/, ''))) throw new Error(`README.md: ${link} is not a page`);
// The guide's links are tested. A record of the past may name a file that is gone: its link then leads to the file's history.
const now = gone.filter((g) => g.startsWith('docs/guide/') || g.startsWith('CONTRIBUTING.md'));
if (now.length) throw new Error(`these lead nowhere: ${now.join(', ')}`);
console.log(`${new Set(pages.values()).size - 1} pages and ${found.length} sources; ${gone.length} links of records to files that are gone`);
