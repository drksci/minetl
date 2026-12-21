// /dossier/minetl/ontology/<vocabulary> is an alias: the vocabulary's permalink is /vocabularies/<id> (IDENTIFIERS.md).
import { createFileRoute } from '@tanstack/react-router'
import { BASE } from '@/lib/ids'
import { vocabularyUrnId } from '@/lib/links'

export const Route = createFileRoute('/dossier/minetl/ontology/$vocabulary')({
  server: {
    handlers: {
      GET: ({ params }) => new Response(null, { status: 301, headers: { location: `${BASE}/vocabularies/${vocabularyUrnId(params.vocabulary)}`, 'cache-control': 'public, max-age=86400' } }),
    },
  },
})
