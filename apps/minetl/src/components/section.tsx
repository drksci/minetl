import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** A page section: a heading, one line on what it holds, then its content. */
export function Section({ id, title, lead, children, className, aside }: { id?: string; title: string; lead?: ReactNode; children: ReactNode; className?: string; aside?: ReactNode }) {
  return (
    <section id={id} className={cn('scroll-mt-20 flex flex-col gap-6', className)} aria-labelledby={id ? `${id}-title` : undefined}>
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div className="flex max-w-2xl flex-col gap-1.5">
          <h2 id={id ? `${id}-title` : undefined} className="text-2xl font-semibold tracking-tight">{title}</h2>
          {lead ? <p className="text-muted-foreground">{lead}</p> : null}
        </div>
        {aside}
      </div>
      {children}
    </section>
  )
}

export function PageShell({ children }: { children: ReactNode }) {
  return <main className="mx-auto flex max-w-6xl flex-col gap-20 px-4 py-12 md:px-6 md:py-16">{children}</main>
}
