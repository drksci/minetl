// Every page below /dossier/minetl other than the index and the ontology lives at one flat slug, minted at build
// (src/lib/ids.ts slugIndex). The URN stays the thing's canonical name: shown on the page and as JSON-LD @id.
import { createFileRoute, notFound } from '@tanstack/react-router'
import { DatasetPage } from '@/components/pages/dataset-page'
import { SourcePage } from '@/components/pages/source-page'
import { TablePage } from '@/components/pages/table-page'
import { VocabularyPage } from '@/components/pages/vocabulary-page'
import { getPage } from '@/lib/content.functions'
import { BASE } from '@/lib/ids'
import type { Page } from '@/lib/types'

function about(page: Page): { title: string; description: string; urn: string } {
  switch (page.kind) {
    case 'source': {
      const o = page.doc.overview
      return { title: `${o.name} · minetl source`, description: `${o.name}, published by ${o.publisher}: how minetl reads and maps it.`, urn: o.urn }
    }
    case 'table':
      return { title: `${page.doc.id} · minetl table`, description: page.doc.about, urn: page.doc.urn }
    case 'vocabulary':
      return { title: `${page.doc.label} · minetl vocabulary`, description: page.doc.description ?? `${page.doc.label}: the terms of a minetl vocabulary.`, urn: `urn:minetl:vocabulary:${page.doc.urn_id}` }
    case 'dataset':
      return { title: `${page.doc.repo} · minetl dataset`, description: page.doc.holds, urn: page.doc.urn }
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
    const a = about(loaderData)
    const url = `https://drksci.com${BASE}/${params.slug}`
    return {
      meta: [{ title: a.title }, { name: 'description', content: a.description }],
      links: [{ rel: 'canonical', href: url }],
      scripts: [{ type: 'application/ld+json', children: JSON.stringify({ '@context': 'https://schema.org', '@id': a.urn, identifier: a.urn, name: a.title.split(' · ')[0], url }) }],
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
    case 'dataset':
      return <DatasetPage d={page.doc} />
  }
}
