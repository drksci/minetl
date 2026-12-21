/// <reference types="vite/client" />
import type { ReactNode } from 'react'
import { HeadContent, Link, Outlet, Scripts, createRootRoute } from '@tanstack/react-router'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { TooltipProvider } from '@/components/ui/tooltip'
import { SiteFooter } from '@/components/site-footer'
import { SiteHeader } from '@/components/site-header'
import { getStatus } from '@/lib/status.functions'
import css from '../styles.css?url'

const TITLE = 'minetl · open mine-site data from governments worldwide'
const DESCRIPTION = 'Open government mine-site data from around the world, harmonised into one model and free on Hugging Face.'

export const Route = createRootRoute({
  loader: () => getStatus(),
  staleTime: 5 * 60_000,
  head: () => ({
    meta: [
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
