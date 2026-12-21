import type { ReactNode } from 'react'
import { Fragment } from 'react'
import { Link } from '@tanstack/react-router'
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from '@/components/ui/breadcrumb'

export interface Crumb {
  label: string
  to?: string
  hash?: string
}

/** Breadcrumbs, a title, the thing's URN, and a line of facts. */
export function PageHeader({ crumbs, title, urn, children, aside }: { crumbs: Crumb[]; title: string; urn?: string; children?: ReactNode; aside?: ReactNode }) {
  return (
    <header className="flex flex-col gap-4">
      <Breadcrumb>
        <BreadcrumbList>
          {crumbs.map((c, i) => (
            <Fragment key={c.label}>
              {i > 0 ? <BreadcrumbSeparator /> : null}
              <BreadcrumbItem>
                {c.to ? (
                  <BreadcrumbLink asChild>
                    <Link to={c.to} hash={c.hash}>{c.label}</Link>
                  </BreadcrumbLink>
                ) : (
                  <BreadcrumbPage>{c.label}</BreadcrumbPage>
                )}
              </BreadcrumbItem>
            </Fragment>
          ))}
        </BreadcrumbList>
      </Breadcrumb>
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div className="flex min-w-0 flex-col gap-2">
          <h1 className="text-3xl font-semibold tracking-tight text-balance md:text-4xl">{title}</h1>
          {urn ? <p className="font-mono text-sm break-all text-muted-foreground">{urn}</p> : null}
        </div>
        {aside}
      </div>
      {children}
    </header>
  )
}

/** Facts as a description list: label above value, wrapping to as many columns as fit. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-8 gap-y-4 border-t pt-4 text-sm sm:grid-cols-3 lg:grid-cols-5">
      {items.map(([k, v]) => (
        <div key={k} className="flex min-w-0 flex-col gap-1">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="font-medium break-words">{v}</dd>
        </div>
      ))}
    </dl>
  )
}
