// @ts-check
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import linksValidator from 'starlight-links-validator';
import llmsTxt from 'starlight-llms-txt';
import { PYTHON, THEMES } from './scripts/ink.mjs';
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
				{ tag: 'script', attrs: { src: `${BASE}/flood.js`, type: 'module' } },
				{ tag: 'script', attrs: { src: `${BASE}/swipe.js`, type: 'module' } },
				{ tag: 'meta', attrs: { property: 'og:image', content: image } },
				{ tag: 'meta', attrs: { property: 'og:image:width', content: '1200' } },
				{ tag: 'meta', attrs: { property: 'og:image:height', content: '630' } },
				{ tag: 'meta', attrs: { property: 'og:image:alt', content: 'minetl: open mine-site data, kept as published' } },
				{ tag: 'meta', attrs: { name: 'twitter:card', content: 'summary_large_image' } },
			],
			components: { Sidebar: './src/components/Sidebar.astro', PageTitle: './src/components/PageTitle.astro' },
			customCss: ['@fontsource-variable/inter', '@fontsource-variable/jetbrains-mono', './src/styles/site.css', './src/styles/figures.css'],
			plugins: [linksValidator(), llmsTxt({ projectName: 'minetl', description, optionalLinks: PAGES })],
			// Code stands on the page itself: no box, no outline, clear colours, and a marker pen for the part that matters.
			expressiveCode: {
				themes: THEMES,
				useStarlightDarkModeSwitch: true,
				useStarlightUiThemeColors: false,
				minSyntaxHighlightingColorContrast: 0,
				shiki: { langs: PYTHON, langAlias: { python: 'pysql' } },
				defaultProps: { overridesByLang: { sh: { frame: 'none' } } },
				styleOverrides: {
					borderRadius: '0', borderWidth: '0', codeBackground: 'transparent', codePaddingInline: '0', codePaddingBlock: '0.25rem', codeFontSize: '0.8125rem', codeLineHeight: '1.7',
					textMarkers: {
						markBackground: 'var(--mark)', insBackground: 'var(--mark)', markBorderColor: 'transparent', insBorderColor: 'transparent',
						lineMarkerAccentWidth: '0', lineDiffIndicatorMarginLeft: '0', insDiffIndicatorContent: "''", inlineMarkerBorderWidth: '0', inlineMarkerBorderRadius: '0.25rem', inlineMarkerPadding: '0.15rem',
					},
					frames: {
						shadowColor: 'transparent', editorBackground: 'transparent', terminalBackground: 'transparent',
						inlineButtonBorderOpacity: '0', inlineButtonBackground: 'var(--sl-color-gray-3)', inlineButtonForeground: 'var(--sl-color-gray-3)',
					},
				},
			},
			lastUpdated: false,
			sidebar: MENU,
		}),
	],
});
