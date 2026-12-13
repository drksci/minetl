// One page per site, rendered by the Worker on request and cached (Workers Caching honours the
// Cache-Control below). Static routes such as /dossier-ama-explore outrank this one.
import { createFileRoute } from '@tanstack/react-router'
import { getSite } from '../server/cards'

export const Route = createFileRoute('/dossier-ama-{$slug}')({
  loader: ({ params }) => getSite({ data: params.slug }),
  headers: () => ({ 'Cache-Control': 'public, max-age=300, s-maxage=86400' }),
  head: ({ loaderData }) => ({
    meta: loaderData ? [{ title: `${loaderData.name}: ${loaderData.status}` }] : [],
    links: loaderData ? [{ rel: 'canonical', href: `https://drksci.com/dossier-ama-${loaderData.slug}` }] : [],
  }),
  component: SitePage,
  notFoundComponent: () => <main><h1>No such site</h1></main>,
})

function SitePage() {
  const c = Route.useLoaderData()
  return (
    <main>
      <p><a href="/dossier-ama">Atlas</a> › {c.region ?? 'Unplaced'}</p>
      <h1>{c.name}</h1>
      <dl>
        <dt>Status</dt><dd>{c.status}</dd>
        <dt>Commodities</dt><dd>{c.commodities.join(', ') || 'Not stated'}</dd>
        <dt>Discovered</dt><dd>{c.year ?? 'Not stated'}</dd>
        <dt>Position</dt><dd>{c.lat.toFixed(5)}, {c.lon.toFixed(5)}</dd>
        <dt>Id</dt><dd>AMA-{c.id.toUpperCase()}</dd>
      </dl>
      <p><a href={`/dossier-ama-explore?sel=AMA-${c.id.toUpperCase()}`}>Open in the explorer</a></p>
    </main>
  )
}
