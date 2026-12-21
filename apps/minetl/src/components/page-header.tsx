import type { ReactNode } from 'react'
import { Crumbs, type Crumb } from '@/components/crumbs'
import { KindTag } from '@/components/element-card'
import type { ElementKind } from '@/lib/kinds'

/** The top of every detail page: plain crumbs, the kind, a plain title, what it is, then its facts. The URN, the
 * permanent technical name, sits small and quiet under the title. */
export function PageHeader({ kind, eyebrow, crumbs, title, urn, children, aside }: {
  kind: ElementKind
  eyebrow?: ReactNode
  crumbs: Crumb[]
  title: string
  urn?: string
  children?: ReactNode
  aside?: ReactNode
}) {
  return (
    <header className="flex flex-col gap-6">
      <Crumbs items={crumbs} />
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div className="flex min-w-0 flex-col gap-3">
          <KindTag kind={kind}>{eyebrow}</KindTag>
          <h1 className="text-4xl font-semibold tracking-tight text-balance md:text-5xl">{title}</h1>
          {urn ? <p className="font-mono text-xs break-all text-muted-foreground/80" title="Permanent name">{urn}</p> : null}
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
