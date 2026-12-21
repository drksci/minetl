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

// Every host but drksci.com is a preview: keep it out of search engines.
const PREVIEW_NOINDEX = `if(location.hostname!=='drksci.com'){var m=document.createElement('meta');m.name='robots';m.content='noindex';document.head.appendChild(m)}`

export const Route = createRootRoute({
  loader: () => getStatus(),
  staleTime: 5 * 60_000,
  head: () => ({
    meta: [
      { charSet: 'utf-8' },
      { name: 'viewport', content: 'width=device-width, initial-scale=1' },
      { title: 'minetl · open mine-site data, one ontology' },
      { name: 'description', content: 'Open government mine-site data, kept as published and expressed through one ontology, on Hugging Face.' },
    ],
    links: [{ rel: 'stylesheet', href: css }, { rel: 'icon', href: 'data:,' }],
    scripts: [{ children: PREVIEW_NOINDEX }],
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
