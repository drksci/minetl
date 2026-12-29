// Opens every page of the built site in a real browser, light and dark, wide and narrow, and fails on what a reader would see
// as broken: a drawing that does not draw or cannot follow the theme, a page wider than the screen, a script error, or a thing that
// is not flat (a shadow, a glow or a gradient). `--shots` also keeps the pictures.
import { mkdirSync, readdirSync } from 'node:fs';
import { dirname, join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { preview } from 'astro';
import { chromium } from 'playwright-core';
import { BASE } from './pages.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dist = join(root, 'dist');
const shots = process.argv.includes('--shots');
const views = [
	{ name: 'wide-light', colorScheme: 'light', viewport: { width: 1360, height: 900 } },
	{ name: 'narrow-dark', colorScheme: 'dark', viewport: { width: 390, height: 844 } },
];
const urls = readdirSync(dist, { recursive: true })
	.filter((f) => f.endsWith('index.html'))
	.map((f) => `${BASE}/${relative('.', dirname(f)).split(sep).join('/')}/`.replace(/\/+/g, '/'));

const server = await preview({ root, logLevel: 'error', server: { port: 4399 } });
const browser = await chromium.launch({ channel: 'chrome' });
const wrong = [];
if (shots) mkdirSync(join(root, 'shots'), { recursive: true });

async function look(context, view, url) {
	const page = await context.newPage();
	page.on('pageerror', (error) => wrong.push(`${url} (${view.name}): ${error.message}`));
	await page.goto(`http://localhost:4399${url}`, { waitUntil: 'load' });
	const found = await page.evaluate(() => ({
		drawings: document.querySelectorAll('.drawing svg').length,
		wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
		raster: [...document.querySelectorAll('main img')].filter(
			(i) => /\.(png|jpe?g|webp|gif|avif)(\?|$)/i.test(i.src) && !i.alt.startsWith('Screenshot'),
		).length,
		cut: [...document.querySelectorAll('.drawing svg')].filter(
			(d) => d.getBoundingClientRect().left < d.parentElement.getBoundingClientRect().left - 1,
		).length,
		undrawn: document.querySelectorAll('pre[data-language="mermaid"]').length,
		raised: [
			...new Set(
				[...document.body.querySelectorAll('*')].flatMap((e) =>
					['', '::before', '::after']
						.filter((part) => {
							const s = getComputedStyle(e, part);
							return s.boxShadow !== 'none' || s.textShadow !== 'none' || s.filter.includes('drop-shadow') || s.backgroundImage.includes('gradient');
						})
						.map((part) => `${e.tagName.toLowerCase()}.${e.getAttribute('class') ?? ''}${part}`),
				),
			),
		],
	}));
	if (found.undrawn) wrong.push(`${url} (${view.name}): ${found.undrawn} drawings are shown as text`);
	if (found.raised.length) wrong.push(`${url} (${view.name}): not flat: ${found.raised.slice(0, 4).join(', ')}`);
	if (found.raster) wrong.push(`${url} (${view.name}): ${found.raster} raster images that are not screenshots`);
	if (found.cut) wrong.push(`${url} (${view.name}): ${found.cut} drawings begin off the screen`);
	if (found.wide > 1) wrong.push(`${url} (${view.name}): ${found.wide}px wider than the screen`);
	if (shots) {
		// Chrome cannot take a picture of a page of any height
		const height = Math.min(await page.evaluate(() => document.documentElement.scrollHeight), 8000);
		await page.screenshot({ path: join(root, 'shots', `${url.replaceAll('/', '_')}${view.name}.png`), fullPage: true, clip: { x: 0, y: 0, width: view.viewport.width, height } });
	}
	await page.close();
	return found.drawings;
}

let drawings = 0;
await Promise.all(
	views.map(async (view) => {
		const context = await browser.newContext(view);
		const queue = [...urls];
		const worker = async () => {
			for (let url = queue.shift(); url; url = queue.shift()) {
				const n = await look(context, view, url);
				drawings += n; // after the wait: the others add to it meanwhile
			}
		};
		await Promise.all([worker(), worker(), worker()]);
	}),
);
await browser.close();
await server.stop();
console.log(`${urls.length} pages, ${drawings / views.length} drawings, ${views.length} views: ${wrong.length} wrong`);
if (wrong.length) console.error(wrong.join('\n'));
process.exit(wrong.length ? 1 : 0);
