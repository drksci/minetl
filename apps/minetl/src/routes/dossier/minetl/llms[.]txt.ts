// llms.txt (llmstxt.org): what minetl is and where its pages and data are, for language models and their users.
import { createFileRoute } from '@tanstack/react-router'
import catalogJson from '@/data/catalog.json'
import ontologyJson from '@/data/ontology.json'
import { BASE } from '@/lib/ids'
import { page, vocabularyPage } from '@/lib/links'
import type { Catalog, Ontology } from '@/lib/types'

const ORIGIN = 'https://drksci.com'
const catalog = catalogJson as unknown as Catalog
const ontology = ontologyJson as unknown as Ontology
const at = (slug: string) => `${ORIGIN}${BASE}/${slug}`

function body(): string {
  const c = catalog.counts
  const active = catalog.sources.filter((s) => s.status !== 'planned')
  return [
    '# minetl',
    '',
    `> Open government mine-site data from around the world, harmonised into one model and free on Hugging Face. ${c.sources} sources catalogued across ${c.countries} countries; one ontology of ${c.entities} entities and ${c.attributes} attributes.`,
    '',
    'minetl fetches each source exactly as its publisher serves it, maps it onto one ontology with the provenance of every value, and resolves the records into one registry of mine sites. Each thing has a URN (urn:minetl:<kind>:<id>); its page is a flat slug under ' + `${ORIGIN}${BASE}/.`,
    '',
    '## Data',
    ...catalog.datasets.map((d) => `- [${d.repo}](${at(page(d.urn))}): ${d.holds}. On Hugging Face: https://huggingface.co/datasets/${d.repo}`),
    '',
    '## Sources being built',
    ...active.map((s) => `- [${s.name}](${at(page(s.urn))}): ${s.publisher}, ${[s.admin1_name, s.country_name].filter(Boolean).join(', ')}`),
    '',
    '## Model',
    `- [Ontology](${ORIGIN}${BASE}/ontology): entities, attributes, relations and checks`,
    ...ontology.vocabularies.map((v) => `- [${v.label}](${at(vocabularyPage(v.urn_id))}): ${v.terms} terms`),
    '',
    '## Optional',
    `- [Sitemap](${ORIGIN}${BASE}/sitemap.xml): every page`,
    `- [Resolver](${ORIGIN}${BASE}/urn/urn:minetl:source:au/qld/minocc): ${BASE}/urn/<urn> answers 301 to the page`,
    '',
  ].join('\n')
}

export const Route = createFileRoute('/dossier/minetl/llms.txt')({
  server: {
    handlers: {
      GET: () => new Response(body(), { headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'public, max-age=3600, s-maxage=3600' } }),
    },
  },
})
