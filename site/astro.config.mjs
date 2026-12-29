// @ts-check
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import linksValidator from 'starlight-links-validator';
import llmsTxt from 'starlight-llms-txt';
import { BASE, GUIDE, MENU, SITE } from './scripts/pages.mjs';

const description =
	'Collects public records from many offices, keeps them exactly as they were served, and says who said every value.';
const image = `${SITE}${BASE}/og.png`;

/** Every page, for a reader that is a program: its text is one file of Markdown. */
const PAGES = GUIDE.map(({ file, section, isOverview }) => ({
	label: isOverview ? section : `${section}: ${file.split('/').at(-1)}`,
	url: `https://raw.githubusercontent.com/drksci/minetl/main/docs/guide/${file}.md`,
}));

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
			components: { Sidebar: './src/components/Sidebar.astro', PageTitle: './src/components/PageTitle.astro' },
			customCss: ['@fontsource-variable/inter', '@fontsource-variable/jetbrains-mono', './src/styles/site.css', './src/styles/figures.css'],
			plugins: [linksValidator(), llmsTxt({ projectName: 'minetl', description, optionalLinks: PAGES })],
			lastUpdated: false,
			sidebar: MENU,
		}),
	],
});
