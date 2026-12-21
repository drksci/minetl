// A term's permalink, /terms/<vocabulary>/<code>, lands on its vocabulary's page at the term (IDENTIFIERS.md section 3).
import { createFileRoute } from '@tanstack/react-router'
import { resolveUrn } from '@/lib/links'

export const Route = createFileRoute('/dossier/minetl/terms/$')({
  server: {
    handlers: {
      GET: ({ params }) => {
        const to = resolveUrn(`urn:minetl:term:${params._splat ?? ''}`)
        return to
          ? new Response(null, { status: 301, headers: { location: to, 'cache-control': 'public, max-age=86400' } })
          : new Response('not found\n', { status: 404, headers: { 'content-type': 'text/plain; charset=utf-8' } })
      },
    },
  },
})
