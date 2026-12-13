// The index first pages (region, commodity, region by commodity): prerendered at build time from the JSON the generator
// wrote (docs/SPEC-APP.md section 3a, D80), so they are static files and never reach this route at request time.
// A slug with no page does reach it: that is a 404, and it is never cached.
import { createFileRoute } from '@tanstack/react-router'
import { IndexView } from '../components/IndexView'
import { Chrome } from '../components/Chrome'
import { loadPage } from '../lib/load'
import { canonical, indexLd, path, type Loaded } from '../lib/pages'

const ld = (o: unknown) => ({ type: 'application/ld+json', children: JSON.stringify(o).replace(/</g, '\\u003c') })

function headFor(l: Loaded | undefined) {
  if (!l) return {}
  const p = l.page
  const here = canonical(p.slug)
  return {
    meta: [{ title: p.title }, { name: 'description', content: p.description }, ...(l.noindex ? [{ name: 'robots', content: 'noindex' }] : [])],
    links: [{ rel: 'canonical', href: here }],
    scripts: [ld(indexLd(p, here))],
  }
}

export const Route = createFileRoute('/dossier-ama-{$slug}')({
  loader: ({ params }) => loadPage({ data: { slug: params.slug } }),
  // the cache header follows the loader's result: a page is cached, a miss (no loader data) is not
  headers: ({ loaderData }) => ({
    'Cache-Control': loaderData ? 'no-cache' : 'no-store',
    ...(loaderData?.noindex ? { 'X-Robots-Tag': 'noindex' } : {}),
  }),
  head: ({ loaderData }) => headFor(loaderData),
  component: Page,
  notFoundComponent: NotFound,
})

function Page() {
  return <IndexView p={Route.useLoaderData().page} />
}

function NotFound() {
  return (
    <Chrome>
      <h1>Page not found</h1>
      <p className="lede">There is no page at this address. <a href={path()}>Start from the atlas</a>.</p>
    </Chrome>
  )
}
