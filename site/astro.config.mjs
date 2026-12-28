// @ts-check
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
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
				{ label: 'Reference', items: section('reference') },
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
