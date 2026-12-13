/// <reference types="vite/client" />
import type { ReactNode } from 'react'
import { HeadContent, Outlet, Scripts, createRootRoute } from '@tanstack/react-router'

export const Route = createRootRoute({
  head: () => ({
    meta: [
      { charSet: 'utf-8' },
      { name: 'viewport', content: 'width=device-width, initial-scale=1' },
      { name: 'robots', content: 'noindex' },
    ],
  }),
  component: () => (
    <Root>
      <Outlet />
    </Root>
  ),
})

function Root({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <HeadContent />
        <style>{`body{font:14px/1.4 system-ui,sans-serif;margin:0;color:#111;background:#fff}
@media (prefers-color-scheme: dark){body{color:#eee;background:#111}}
main{padding:16px;max-width:1100px;margin:0 auto}`}</style>
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  )
}
