// Makes the site's pages from the guide in docs/guide. Nothing it writes is committed. A page is changed there, never here.
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, posix } from 'node:path';
import { fileURLToPath } from 'node:url';
import { draw } from './draw.mjs';
import { example, output } from './examples.mjs';
import { figure } from './figures.mjs';
import { BASE, GUIDE, REPO, SECTIONS, SITE } from './pages.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const CONTENT = join(ROOT, 'site', 'src', 'content', 'docs');
const read = (path) => readFileSync(join(ROOT, path), 'utf8');
/** Repository file -> page of the site. The two indexes are the front page and its menu. */
const pages = new Map([['README.md', ''], ['docs/README.md', ''], ['docs/guide/README.md', ''], ['CONTRIBUTING.md', 'guide/contributing']]);
for (const { file } of GUIDE) pages.set(`docs/guide/${file}.md`, `guide/${file}`);
for (const file of readdirSync(join(ROOT, 'docs/guide'), { recursive: true }).filter((f) => f.endsWith('.md')))
	if (!pages.has(`docs/guide/${file}`)) throw new Error(`docs/guide/${file} is not in the menu: add it to GUIDE in site/scripts/pages.mjs`);

/** A link of a repository file, as the site has it: a page here, or the file on GitHub. Nothing for one that leads nowhere. */
function linked(from, target) {
	if (/^(https?:|mailto:|#)/.test(target) || target.startsWith(`${BASE}/`)) return target;
	const [path, anchor] = target.split('#');
	const to = posix.normalize(posix.join(posix.dirname(from), path)).replace(/\/$/, '');
	const hash = anchor ? `#${anchor}` : '';
	if (pages.has(to)) return `${BASE}/${pages.get(to)}/`.replace(/\/+$/, '/') + hash;
	if (!existsSync(join(ROOT, to))) return undefined;
	return `${REPO}/${statSync(join(ROOT, to)).isDirectory() ? 'tree' : 'blob'}/main/${to}${hash}`;
}

/** The text outside code, changed; code stays as it is. */
/** The same question in several languages: a tab for each block of code. */
const LANGUAGES = { graphql: 'GraphQL <small>draft</small>', python: 'Python' };
let groups = 0;
const tabbed = (text) =>
	text.replace(/^<!-- tabs -->$([\s\S]*?)^<!-- \/tabs -->$/gm, (_, inside) => {
		const name = `code${groups++}`;
		const blocks = [...inside.matchAll(/^```(\w+)[\s\S]*?^```$/gm)];
		const labels = blocks.map(([, language], i) => `<input type="radio" name="${name}" id="${name}-${i}"${i ? '' : ' checked'}><label for="${name}-${i}">${LANGUAGES[language]}</label>`).join('');
		return `<div class="fig code"><div class="tabs">${labels}\n${blocks.map(([block]) => `<div class="view">\n\n${block}\n\n</div>`).join('\n')}\n</div></div>`;
	});

const outsideCode = (text, change) =>
	text.split(/(^[ \t]*```[\s\S]*?^[ \t]*```[ \t]*$)/m).map((block, i) =>
		i % 2 ? block : block.split(/((?<!`)(?:`(?!`)(?:[^`\n]|\n(?!\s*\n))+`|``(?:[^\n])+?``)(?!`))/).map((part, k) => (k % 2 ? part : change(part))).join(''),
	).join('');

const TAGS = 'a|b|i|em|strong|br|details|summary|sub|sup|kbd|p|div|span|img|table|tr|td|th|h[1-6]';
const gone = [];

/** `<source>` in a sentence is a word, not a tag. */
const words = (text) => text.replace(new RegExp(`<(?!/?(?:${TAGS})\\b|!--|https?:)`, 'g'), '&lt;');

const plain = (text) => text.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[*`]|\b_|_\b/g, '').replace(/\s+/g, ' ').trim();

function page(from, { title, change = (text) => text, ...more } = {}) {
	const text = read(from);
	const heading = /^# (.+)$/m.exec(text);
	if (!heading) throw new Error(`${from} has no title`);
	const own = text.slice(heading.index + heading[0].length);
	const body = change(own);
	const first = /^\s*(?:#+ .*\s+)*([^#`<|>\-\s][\s\S]*?)\n\s*\n/.exec(own);
	const about = first ? plain(first[1]) : '';
	// the day of the last change, where the history is there to say it
	const day = execFileSync('git', ['log', '-1', '--format=%cs', '--', from], { cwd: ROOT, encoding: 'utf8' }).trim();
	const front = {
		...(day ? { lastUpdated: day } : {}),
		title: title ?? plain(heading[1]),
		description: about.length > 180 ? `${about.slice(0, 177).replace(/\s\S*$/, '')}…` : about,
		editUrl: `${REPO}/edit/main/${from}`,
		...more,
	};
	const out = join(CONTENT, `${pages.get(from)}.md`);
	const links = (part) =>
		part.replace(/\]\(([^)\s]+)\)/g, (_, target) => {
			const to = linked(from, target);
			if (to) return `](${to})`;
			gone.push(`${from}: ${target}`);
			return `](${target})`;
		});
	const drawn = (md) =>
		md.replace(/^<!-- example: (\w+) -->$/gm, (_, name) => example(name, read)).replace(/^<!-- output: (\w+) -->$/gm, (_, name) => output(name, read)).replace(/^<!-- figure: (\w+) -->$/gm, (_, name) => figure(name)).replace(/^```mermaid\n([\s\S]*?)^```$/gm, (_, drawing, at) => draw(drawing, plain(md.slice(0, at).match(/^#+ .+$/gm)?.at(-1)?.replace(/^#+ /, '') ?? front.title)));
	const yaml = Object.entries(front).map(([key, value]) => `${key}: ${key === 'lastUpdated' ? value : JSON.stringify(value)}`).join('\n');
	mkdirSync(dirname(out), { recursive: true });
	writeFileSync(out, `---\n${yaml}\n---\n${drawn(tabbed(outsideCode(body, (part) => links(words(part)))))}`);
}

for (const { name } of readdirSync(CONTENT, { withFileTypes: true }).filter((d) => d.isDirectory())) rmSync(join(CONTENT, name), { recursive: true });

for (const { file, section, isOverview, draft: isDraft } of GUIDE) {
	const from = `docs/guide/${file}.md`;
	// the first lines of a draft say what it waits for
	const marked = (text) => text.replace(/^\s*((?:> .*\n)+)/, (_, said) => `\n:::caution[Draft]\n${said.replace(/^> /gm, '').replace(/^\*\*Draft\.\*\* /, '')}:::\n`);
	const change = (text) => (isDraft ? marked(text) : text).replace(/<!--(?! (?:(?:figure|example|output): |tabs|\/tabs))[\s\S]*?-->/g, '');
	const { title } = /^# (?<title>.+)$/m.exec(read(from)).groups;
	const name = isOverview ? title : `${title} · ${section}`;
	page(from, { change, head: [{ tag: 'title', content: `${name} | minetl` }] });
}
page('CONTRIBUTING.md');
// an overview leads to every page of its section
for (const { label, overview, pages: listed } of SECTIONS) {
	if (!overview) continue;
	const text = read(`docs/guide/${overview}.md`);
	const lost = listed.filter((file) => !text.includes(file === 'contributing' ? '(../../CONTRIBUTING.md)' : `(${file}.md)`));
	if (lost.length) throw new Error(`docs/guide/${overview}.md does not lead to these pages of ${label}: ${lost.join(', ')}`);
}
// the front page on GitHub leads here, so what it leads to has to be here
const slugs = new Set([...pages.values(), 'llms.txt']);
for (const [link, slug] of read('README.md').matchAll(new RegExp(`${SITE}${BASE}/([^)"\\s#]*)`, 'g')))
	if (!slugs.has(slug.replace(/\/$/, ''))) throw new Error(`README.md: ${link} is not a page`);
if (gone.length) throw new Error(`these lead nowhere: ${gone.join(', ')}`);
console.log(`${new Set(pages.values()).size - 1} pages`);
