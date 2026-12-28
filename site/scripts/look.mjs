// Opens every page of the built site in a real browser, light and dark, wide and narrow, and fails on what a reader would see
// as broken: a drawing that does not draw or cannot follow the theme, a page wider than the screen, a script error. `--shots` also keeps the pictures.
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
	const drawings = page.locator('pre.mermaid');
	const n = await drawings.count();
	await page
		.waitForFunction(() => [...document.querySelectorAll('pre.mermaid')].every((d) => d.querySelector('svg')), null, { timeout: 20_000 })
		.catch(() => wrong.push(`${url} (${view.name}): a drawing did not draw`));
	const found = await page.evaluate(() => ({
		wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
		raster: [...document.querySelectorAll('main img')].filter(
			(i) => /\.(png|jpe?g|webp|gif|avif)(\?|$)/i.test(i.src) && !i.alt.startsWith('Screenshot'),
		).length,
		cut: [...document.querySelectorAll('pre.mermaid svg')].filter(
			(d) => d.getBoundingClientRect().left < d.parentElement.getBoundingClientRect().left - 1,
		).length,
		failed: [...document.querySelectorAll('pre.mermaid')].filter((d) => /Syntax error|mermaid version/i.test(d.textContent ?? '')).length,
	}));
	if (found.failed) wrong.push(`${url} (${view.name}): ${found.failed} drawings have a mistake`);
	if (found.raster) wrong.push(`${url} (${view.name}): ${found.raster} raster images that are not screenshots`);
	if (found.cut) wrong.push(`${url} (${view.name}): ${found.cut} drawings begin off the screen`);
	if (found.wide > 1) wrong.push(`${url} (${view.name}): ${found.wide}px wider than the screen`);
	if (shots) {
		// Chrome cannot take a picture of a page of any height
		const height = Math.min(await page.evaluate(() => document.documentElement.scrollHeight), 8000);
		await page.screenshot({ path: join(root, 'shots', `${url.replaceAll('/', '_')}${view.name}.png`), fullPage: true, clip: { x: 0, y: 0, width: view.viewport.width, height } });
	}
	await page.close();
	return n;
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
