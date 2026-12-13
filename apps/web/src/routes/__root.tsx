/// <reference types="vite/client" />
import type { ReactNode } from 'react'
import { HeadContent, Outlet, Scripts, createRootRoute } from '@tanstack/react-router'
// The drksci tokens, by their own names. One generated file, shared with the explorer (site/); built
// into a content-hashed file under dossier-ama-assets/_app/.
import tokens from '../../../../site/tokens.css?url'
import appCss from '../styles/app.css?url'

// Every host but the production one is a preview: ask search engines to leave it out. The pages are
// static files, so this runs in the browser; a crawler that does not run scripts sees the plain page.
const PREVIEW_NOINDEX = `if(location.hostname!=='drksci.com'){var m=document.createElement('meta');m.name='robots';m.content='noindex';document.head.appendChild(m)}`

export const Route = createRootRoute({
  head: () => ({
    meta: [{ charSet: 'utf-8' }, { name: 'viewport', content: 'width=device-width, initial-scale=1, viewport-fit=cover' }],
    links: [
      { rel: 'icon', href: 'data:,' },
      { rel: 'stylesheet', href: tokens },
      { rel: 'stylesheet', href: appCss },
    ],
    scripts: [{ children: PREVIEW_NOINDEX }],
  }),
  component: () => (
    <Root>
      <Outlet />
    </Root>
  ),
})

function Root({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="light">
      <head>
        <HeadContent />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  )
}
