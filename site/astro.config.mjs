// @ts-check
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import linksValidator from 'starlight-links-validator';
import llmsTxt from 'starlight-llms-txt';
import { BASE, SITE, drafts, section } from './scripts/pages.mjs';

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
				{ label: 'Design', items: section('design') },
				{ label: 'Use', items: section('use') },
				{ label: 'Extend', items: section('extend') },
				{ label: 'Project', items: [...section('project'), 'guide/contributing'] },
				{ label: 'Drafts', collapsed: true, items: drafts() },
				{ label: 'Requirements', collapsed: true, items: [{ autogenerate: { directory: 'requirements' } }] },
				{ label: 'Decisions', collapsed: true, items: [{ autogenerate: { directory: 'decisions' } }] },
				{ label: 'Plans', collapsed: true, items: [{ autogenerate: { directory: 'plans' } }] },
				{ label: 'Legacy', collapsed: true, items: [{ autogenerate: { directory: 'legacy' } }] },
				{ label: 'Records', collapsed: true, items: [{ autogenerate: { directory: 'records' } }] },
				{ label: 'Studies', collapsed: true, items: [{ autogenerate: { directory: 'studies' } }] },
			],
		}),
	],
});
