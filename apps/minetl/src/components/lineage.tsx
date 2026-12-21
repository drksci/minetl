// The lineage figure: extract, transform, load, as five stores from the publisher to enrichment.
// A plain ordered list, so it reads in order without styles or scripts; the grid lays it out left to right.
import { ArrowDownIcon, ArrowRightIcon } from 'lucide-react'
import { StatusLabel } from '@/components/status'
import type { Status } from '@/lib/manifest'
import { cn } from '@/lib/utils'

export interface Stage {
  phase: 'Extract' | 'Transform' | 'Load'
  name: string
  what: string
  where: string
  status: Status
  figure?: string
  /** A run-state line in CocoIndex's style: counts per state, e.g. "2 in progress · 17 planned". */
  ledger?: string
}

const PHASES: { name: Stage['phase']; span: string; says: string }[] = [
  { name: 'Extract', span: 'md:col-span-2', says: 'fetch each source as published' },
  { name: 'Transform', span: 'md:col-span-1', says: 'map onto the ontology' },
  { name: 'Load', span: 'md:col-span-2', says: 'resolve and publish' },
]

export function Lineage({ stages }: { stages: Stage[] }) {
  return (
    <figure className="flex flex-col gap-3">
      <div className="grid gap-2 max-md:hidden md:grid-cols-5" aria-hidden>
        {PHASES.map((p) => (
          <div key={p.name} className={cn('flex items-baseline gap-2 border-t-2 border-foreground pt-2', p.span)}>
            <span className="text-sm font-semibold">{p.name}</span>
            <span className="text-xs text-muted-foreground">{p.says}</span>
          </div>
        ))}
      </div>
      <ol className="grid gap-2 md:grid-cols-5">
        {stages.map((s, i) => (
          <li key={s.name} className="relative flex flex-col gap-2 rounded-lg border bg-card p-4">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground md:hidden">{s.phase}</span>
            <div className="flex items-baseline justify-between gap-2">
              <h3 className="font-semibold">{s.name}</h3>
              {s.figure ? <span className="font-mono text-sm tabular-nums">{s.figure}</span> : null}
            </div>
            <p className="text-sm text-muted-foreground">{s.what}</p>
            {s.ledger ? <p className="text-xs tabular-nums">{s.ledger}</p> : null}
            <p className="mt-auto break-all font-mono text-xs text-muted-foreground">{s.where}</p>
            <StatusLabel status={s.status} className="text-xs" />
            {i < stages.length - 1 ? (
              <span className="absolute z-10 flex size-6 items-center justify-center rounded-full border bg-background text-muted-foreground max-md:-bottom-4 max-md:left-1/2 max-md:-translate-x-1/2 md:-right-4 md:top-1/2 md:-translate-y-1/2" aria-hidden>
                <ArrowRightIcon className="size-3.5 max-md:hidden" />
                <ArrowDownIcon className="size-3.5 md:hidden" />
              </span>
            ) : null}
          </li>
        ))}
      </ol>
      <figcaption className="text-sm text-muted-foreground">
        Raw is kept byte for byte and only added to; everything after it is rebuilt from raw and a pinned catalogue, never edited by hand.
      </figcaption>
    </figure>
  )
}
