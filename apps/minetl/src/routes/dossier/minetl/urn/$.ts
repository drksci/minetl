// /dossier/minetl/urn/<urn> answers 301 to the permalink (docs/minetl/IDENTIFIERS.md section 3).
import { createFileRoute } from '@tanstack/react-router'
import { resolveUrn } from '@/lib/links'

export const Route = createFileRoute('/dossier/minetl/urn/$')({
  server: {
    handlers: {
      GET: ({ params }) => {
        const to = resolveUrn(params._splat ?? '')
        return to
          ? new Response(null, { status: 301, headers: { location: to, 'cache-control': 'public, max-age=86400' } })
          : new Response('not a minetl URN\n', { status: 404, headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' } })
      },
    },
  },
})
