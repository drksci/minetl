// Every page below /dossier/minetl other than the index and the ontology lives at one flat slug, minted at build
// (src/lib/ids.ts slugIndex). The URN stays the thing's canonical name: shown on the page and as JSON-LD @id.
import { createFileRoute, notFound } from '@tanstack/react-router'
import { CardPage } from '@/components/pages/card-page'
import { DatasetPage } from '@/components/pages/dataset-page'
import { SourcePage } from '@/components/pages/source-page'
import { TablePage } from '@/components/pages/table-page'
import { TermPage } from '@/components/pages/term-page'
import { VocabularyPage } from '@/components/pages/vocabulary-page'
import { getPage } from '@/lib/content.functions'
import { BASE } from '@/lib/ids'
import type { Page } from '@/lib/types'

const ORIGIN = 'https://drksci.com'
const DRKSCI = { '@type': 'Organization', name: 'drksci', url: ORIGIN }

/** Title, description, URN and the schema.org description of a page's thing. */
function about(page: Page, url: string): { title: string; description: string; urn: string; ld: Record<string, unknown> } {
  switch (page.kind) {
    case 'source': {
      const o = page.doc.overview
      const description = `${o.name}, published by ${o.publisher}: what it holds and how minetl reads it into one model.`
      return {
        title: `${o.name} · minetl`, description, urn: o.urn,
        ld: { '@type': 'Dataset', name: o.name, description, url, identifier: o.urn, publisher: { '@type': 'Organization', name: o.publisher },
          ...(o.licence_url ? { license: o.licence_url } : {}), ...(o.url ? { isBasedOn: o.url } : {}),
          spatialCoverage: { '@type': 'Place', name: [o.admin1_name, o.country_name].filter(Boolean).join(', ') } },
      }
    }
    case 'table':
      return { title: `${page.doc.title} · minetl`, description: page.doc.about, urn: page.doc.urn, ld: { '@type': 'Dataset', name: page.doc.title, description: page.doc.about, url, identifier: page.doc.urn, creator: DRKSCI } }
    case 'vocabulary': {
      const description = page.doc.description ?? `${page.doc.label}: the terms of a minetl vocabulary.`
      const urn = `urn:minetl:vocabulary:${page.doc.urn_id}`
      return { title: `${page.doc.label} · minetl`, description, urn, ld: { '@type': 'DefinedTermSet', name: page.doc.label, description, url, identifier: urn } }
    }
    case 'term': {
      const { term, vocabulary } = page.doc
      const description = term.description ?? `${term.label}, a term of the ${vocabulary.label} vocabulary.`
      const urn = `urn:minetl:term:${vocabulary.urn_id}/${term.code.toLowerCase().replaceAll('_', '-')}`
      return { title: `${term.label} · ${vocabulary.label} · minetl`, description, urn,
        ld: { '@type': 'DefinedTerm', name: term.label, termCode: term.code, description, url, identifier: urn, inDefinedTermSet: `urn:minetl:vocabulary:${vocabulary.urn_id}` } }
    }
    case 'card': {
      const c = page.doc
      const description = c.summary ?? `${c.title}, as minetl's current edition publishes it.`
      return { title: `${c.title} · minetl`, description, urn: c.urn, ld: { '@type': c.kind === 'term' ? 'DefinedTerm' : 'Dataset', name: c.title, description, url, identifier: c.urn, creator: DRKSCI } }
    }
    case 'dataset': {
      const d = page.doc
      return { title: `${d.repo} · minetl`, description: d.holds, urn: d.urn,
        ld: { '@type': 'Dataset', name: d.repo, description: d.holds, url, identifier: d.urn, creator: DRKSCI, isAccessibleForFree: true,
          distribution: { '@type': 'DataDownload', contentUrl: `https://huggingface.co/datasets/${d.repo}`, encodingFormat: 'application/vnd.apache.parquet' } } }
    }
  }
}

export const Route = createFileRoute('/dossier/minetl/$slug')({
  loader: async ({ params }) => {
    const page = await getPage({ data: params.slug })
    if (!page) throw notFound()
    return page
  },
  head: ({ loaderData, params }) => {
    if (!loaderData) return {}
    const url = `${ORIGIN}${BASE}/${params.slug}`
    const a = about(loaderData, url)
    return {
      meta: [
        { title: a.title }, { name: 'description', content: a.description },
        { property: 'og:title', content: a.title }, { property: 'og:description', content: a.description }, { property: 'og:url', content: url },
      ],
      links: [{ rel: 'canonical', href: url }],
      scripts: [{ type: 'application/ld+json', children: JSON.stringify({ '@context': 'https://schema.org', '@id': a.urn, ...a.ld }) }],
    }
  },
  component: SlugPage,
})

function SlugPage() {
  const page = Route.useLoaderData()
  switch (page.kind) {
    case 'source':
      return <SourcePage s={page.doc} />
    case 'table':
      return <TablePage t={page.doc} />
    case 'vocabulary':
      return <VocabularyPage v={page.doc} />
    case 'term':
      return <TermPage doc={page.doc} />
    case 'dataset':
      return <DatasetPage d={page.doc} />
    case 'card':
      return <CardPage c={page.doc} />
  }
}
