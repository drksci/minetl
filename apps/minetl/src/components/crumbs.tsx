// Breadcrumbs in plain words, always starting at minetl (shadcn Breadcrumb). A crumb is a page of this site:
// a slug, the ontology, or an anchor on the index.
import { Fragment } from 'react'
import { Link } from '@tanstack/react-router'
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from '@/components/ui/breadcrumb'

export interface Crumb {
  label: string
  /** A page: /dossier/minetl/<slug>. */
  slug?: string
  /** The ontology page. */
  ontology?: boolean
  /** An anchor on the index. */
  hash?: string
}

export function Crumbs({ items }: { items: Crumb[] }) {
  const all: Crumb[] = [{ label: 'minetl', hash: '' }, ...items]
  return (
    <Breadcrumb>
      <BreadcrumbList>
        {all.map((c, i) => (
          <Fragment key={`${c.label}-${i}`}>
            {i > 0 ? <BreadcrumbSeparator /> : null}
            <BreadcrumbItem className={i === all.length - 1 ? 'min-w-0' : undefined}>
              {i === all.length - 1 ? (
                <BreadcrumbPage className="truncate">{c.label}</BreadcrumbPage>
              ) : (
                <BreadcrumbLink asChild>
                  {c.slug ? (
                    <Link to="/dossier/minetl/$slug" params={{ slug: c.slug }}>{c.label}</Link>
                  ) : c.ontology ? (
                    <Link to="/dossier/minetl/ontology">{c.label}</Link>
                  ) : (
                    <Link to="/dossier/minetl" hash={c.hash || undefined}>{c.label}</Link>
                  )}
                </BreadcrumbLink>
              )}
            </BreadcrumbItem>
          </Fragment>
        ))}
      </BreadcrumbList>
    </Breadcrumb>
  )
}
