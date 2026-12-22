/// <reference types="vite/client" />
import { useEffect, type ReactNode } from 'react'
import { HeadContent, Link, Outlet, Scripts, createRootRoute, useRouter } from '@tanstack/react-router'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { TooltipProvider } from '@/components/ui/tooltip'
import { SiteFooter } from '@/components/site-footer'
import { SiteHeader } from '@/components/site-header'
import { watchRelease } from '@/lib/release'
import { getStatus } from '@/lib/status.functions'
import css from '../styles.css?url'

const TITLE = 'minetl · open mine-site data from governments worldwide'
const DESCRIPTION = 'Open government mine-site data from around the world, harmonised into one model and free on Hugging Face.'

export const Route = createRootRoute({
  loader: () => getStatus(),
  staleTime: 5 * 60_000,
  head: ({ loaderData }) => ({
    meta: [
      { name: 'release-data', content: loaderData?.sha ?? '' },
      { charSet: 'utf-8' },
      { name: 'viewport', content: 'width=device-width, initial-scale=1' },
      { title: TITLE },
      { name: 'description', content: DESCRIPTION },
      { property: 'og:site_name', content: 'minetl · drksci' },
      { property: 'og:type', content: 'website' },
      { property: 'og:title', content: TITLE },
      { property: 'og:description', content: DESCRIPTION },
      { name: 'twitter:card', content: 'summary' },
    ],
    links: [{ rel: 'stylesheet', href: css }, { rel: 'icon', href: 'data:,' }, { rel: 'sitemap', type: 'application/xml', href: '/dossier/minetl/sitemap.xml' }],
  }),
  component: RootComponent,
  notFoundComponent: NotFound,
})

function RootComponent() {
  const status = Route.useLoaderData()
  useReleaseWatch()
  return (
    <Document>
      <TooltipProvider>
        <SiteHeader />
        {status.staleSince ? (
          <div className="mx-auto max-w-6xl px-4 pt-6 md:px-6">
            <Alert>
              <AlertTitle>Hugging Face has not answered since {new Date(status.staleSince).toUTCString()}</AlertTitle>
              <AlertDescription>{status.notice ?? 'This page shows the last data it read.'}</AlertDescription>
            </Alert>
          </div>
        ) : null}
        <Outlet />
        <SiteFooter status={status} />
      </TooltipProvider>
    </Document>
  )
}

/** Reloads a tab that is behind the deployed release (lib/release.ts). */
function useReleaseWatch() {
  const router = useRouter()
  useEffect(() => watchRelease({
    url: '/dossier/minetl/_version',
    // Read once: the loader's later answers are not what this document was rendered from.
    release: { build: __BUILD_COMMIT__, data: document.querySelector<HTMLMetaElement>('meta[name="release-data"]')?.content || null },
    onNavigate: (go) => router.subscribe('onBeforeNavigate', (e) => { if (e.fromLocation && e.hrefChanged) go(e.toLocation.publicHref) }),
  }), [router])
}

function Document({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="light">
      <head>
        <HeadContent />
      </head>
      <body className="min-h-dvh antialiased">
        {children}
        <Scripts />
      </body>
    </html>
  )
}

function NotFound() {
  return (
    <main className="mx-auto max-w-6xl px-4 py-24 md:px-6">
      <Empty>
        <EmptyHeader>
          <EmptyTitle>Not found</EmptyTitle>
          <EmptyDescription>minetl has no page at this address.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button asChild variant="outline">
            <Link to="/dossier/minetl">Back to minetl</Link>
          </Button>
        </EmptyContent>
      </Empty>
    </main>
  )
}
