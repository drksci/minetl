// /dossier/minetl/urn/<urn> answers 301 to the page that shows the thing; URNs are the canonical names.
import { createFileRoute } from '@tanstack/react-router'
import { resolveUrn } from '@/lib/pages.server'

export const Route = createFileRoute('/dossier/minetl/urn/$')({
  server: {
    handlers: {
      GET: ({ params }) => {
        const to = resolveUrn(params._splat ?? '')
        return to
          ? new Response(null, { status: 301, headers: { location: to, 'cache-control': 'public, max-age=86400' } })
          : new Response('no page for this URN\n', { status: 404, headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' } })
      },
    },
  },
})
