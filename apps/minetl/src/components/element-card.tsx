// The card for any element, with one anatomy: kind (icon and colour), plain title, what it is, two to four big
// figures, a small visual, and the next step. shadcn Card composition; used for previews and related links.
import type { ReactNode } from 'react'
import { Link } from '@tanstack/react-router'
import { ArrowRightIcon } from 'lucide-react'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { KIND, type ElementKind } from '@/lib/kinds'
import { cn } from '@/lib/utils'

export interface Figure {
  value: ReactNode
  label: string
}

export function KindTag({ kind, children }: { kind: ElementKind; children?: ReactNode }) {
  const { icon: Icon, label, color } = KIND[kind]
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
      <span className="flex size-5 items-center justify-center rounded-md text-white" style={{ background: color }}>
        <Icon className="size-3" aria-hidden />
      </span>
      {children ?? label}
    </span>
  )
}

export function Figures({ items, className }: { items: Figure[]; className?: string }) {
  return (
    <dl className={cn('grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-[repeat(auto-fit,minmax(7rem,1fr))]', className)}>
      {items.map((f) => (
        <div key={f.label} className="flex flex-col-reverse gap-0.5">
          <dt className="text-xs text-muted-foreground">{f.label}</dt>
          <dd className="text-2xl font-semibold tracking-tight tabular-nums">{f.value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function ElementCard({ kind, eyebrow, title, what, figures, visual, slug, href, action, className }: {
  kind: ElementKind
  eyebrow?: ReactNode
  title: string
  what?: ReactNode
  figures?: Figure[]
  visual?: ReactNode
  /** A page of this site: /dossier/minetl/<slug>. */
  slug?: string
  /** Or an address elsewhere. */
  href?: string
  action?: string
  className?: string
}) {
  const next = action ?? 'Open'
  return (
    <Card className={cn('relative transition-shadow hover:shadow-md', className)} style={{ borderTop: `3px solid ${KIND[kind].color}` }}>
      <CardHeader>
        <KindTag kind={kind}>{eyebrow}</KindTag>
        <CardTitle className="pt-1 text-lg leading-snug text-balance">{title}</CardTitle>
        {what ? <CardDescription className="text-pretty">{what}</CardDescription> : null}
      </CardHeader>
      {visual || figures?.length ? (
        <CardContent className="flex flex-col gap-4">
          {visual}
          {figures?.length ? <Figures items={figures} /> : null}
        </CardContent>
      ) : null}
      {slug || href ? (
        <CardFooter className="mt-auto">
          {slug ? (
            <Link to="/dossier/minetl/$slug" params={{ slug }} className="inline-flex items-center gap-1 text-sm font-medium after:absolute after:inset-0">
              {next} <ArrowRightIcon className="size-4" aria-hidden />
            </Link>
          ) : (
            <a href={href} rel="noreferrer" className="inline-flex items-center gap-1 text-sm font-medium after:absolute after:inset-0">
              {next} <ArrowRightIcon className="size-4" aria-hidden />
            </a>
          )}
        </CardFooter>
      ) : null}
    </Card>
  )
}
