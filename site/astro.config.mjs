// @ts-check
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import mermaid from 'astro-mermaid';
import linksValidator from 'starlight-links-validator';
import llmsTxt from 'starlight-llms-txt';
import { BASE, SITE, section } from './scripts/pages.mjs';

const description =
	'Open government data about mine sites: kept exactly as each publisher served it, and joined into one record a site.';
const image = `${SITE}${BASE}/og.png`;

export default defineConfig({
	site: SITE,
	base: BASE,
	trailingSlash: 'always',
	integrations: [
		mermaid({
			theme: 'neutral',
			autoTheme: true,
			mermaidConfig: {
				fontFamily: "'Inter Variable', system-ui, sans-serif",
				// drawn at its own size: the page scales it to a desk, and lets a phone scroll it (site.css)
				flowchart: { useMaxWidth: false, padding: 14, nodeSpacing: 36, rankSpacing: 44, wrappingWidth: 260 },
				sequence: { useMaxWidth: false, actorMargin: 12, width: 96, height: 48, messageFontSize: 14 },
				state: { useMaxWidth: false },
				er: { useMaxWidth: false },
				class: { useMaxWidth: false },
			},
		}),
		starlight({
			title: 'minetl',
			description,
			logo: { light: './src/assets/mark-light.svg', dark: './src/assets/mark-dark.svg', alt: '' },
			favicon: '/favicon.svg',
			social: [
				{ icon: 'github', label: 'GitHub', href: 'https://github.com/drksci/minetl' },
				{ icon: 'seti:db', label: 'Datasets on Hugging Face', href: 'https://huggingface.co/drksci' },
			],
			head: [
				{ tag: 'meta', attrs: { property: 'og:image', content: image } },
				{ tag: 'meta', attrs: { property: 'og:image:width', content: '1200' } },
				{ tag: 'meta', attrs: { property: 'og:image:height', content: '630' } },
				{ tag: 'meta', attrs: { property: 'og:image:alt', content: 'minetl: open mine-site data, kept as published' } },
				{ tag: 'meta', attrs: { name: 'twitter:card', content: 'summary_large_image' } },
			],
			customCss: ['@fontsource-variable/inter', '@fontsource-variable/jetbrains-mono', './src/styles/site.css'],
			plugins: [linksValidator(), llmsTxt({ projectName: 'minetl', description })],
			lastUpdated: false,
			sidebar: [
				{ label: 'Start', items: section('start') },
				{ label: 'How it works', items: section('works') },
				{ label: 'Take part', items: [...section('part'), 'guide/contributing'] },
				{ label: 'Requirements', collapsed: true, items: [{ autogenerate: { directory: 'requirements' } }] },
				{ label: 'Design decisions', collapsed: true, items: [{ autogenerate: { directory: 'decisions' } }] },
				{ label: 'Design of the rebuild', collapsed: true, items: [{ autogenerate: { directory: 'design' } }] },
				{ label: 'Current pipeline (frozen)', collapsed: true, items: [{ autogenerate: { directory: 'current-pipeline' } }] },
				{ label: 'Records', collapsed: true, items: [{ autogenerate: { directory: 'records' } }] },
				{ label: 'Studies', collapsed: true, items: [{ autogenerate: { directory: 'studies' } }] },
			],
		}),
	],
});
