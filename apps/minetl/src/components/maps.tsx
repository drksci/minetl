// Maps drawn at build (scripts/postprocess.ts, d3-geo over Natural Earth): plain SVG, server-rendered, no map library
// in the browser. The world shades each country by how many sources it has (one hue, light to dark); a source's map
// shows a sample of its sites.
import worldJson from '@/data/world.json'
import { cn } from '@/lib/utils'

interface World { width: number; height: number; countries: { id: string | null; name: string; d: string }[] }
const world = worldJson as World

/** Five steps of the source colour, light to dark, for 1, 2-3, 4-9, 10-29 and 30+ sources. */
const STEPS = [1, 2, 4, 10, 30]
const shade = (n: number) => `color-mix(in oklab, var(--chart-1) ${[28, 44, 62, 80, 100][STEPS.filter((s) => n >= s).length - 1]}%, var(--background))`

export function WorldMap({ counts, active, className }: { counts: Record<string, number>; active?: Set<string>; className?: string }) {
  return (
    <figure className={cn('flex flex-col gap-3', className)}>
      <svg viewBox={`0 0 ${world.width} ${world.height}`} role="img" aria-label="Countries with catalogued sources" className="h-auto w-full">
        {world.countries.map((c, i) => {
          const n = (c.id && counts[c.id]) || 0
          return (
            <path key={`${c.id}-${i}`} d={c.d} fill={n ? shade(n) : 'var(--muted)'} stroke="var(--background)" strokeWidth={0.6} className={cn(n && 'transition-opacity hover:opacity-80', c.id && active?.has(c.id) && 'stroke-status-progress')} style={c.id && active?.has(c.id) ? { strokeWidth: 1.5 } : undefined}>
              <title>{n ? `${c.name}: ${n} ${n === 1 ? 'source' : 'sources'}` : c.name}</title>
            </path>
          )
        })}
      </svg>
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span>Sources per country</span>
        {STEPS.map((s, i) => (
          <span key={s} className="inline-flex items-center gap-1.5">
            <span className="inline-block size-3 rounded-sm" style={{ background: shade(s) }} aria-hidden />
            {i === STEPS.length - 1 ? `${s}+` : s === (STEPS[i + 1] ?? 0) - 1 ? s : `${s}–${(STEPS[i + 1] ?? 0) - 1}`}
          </span>
        ))}
      </figcaption>
    </figure>
  )
}

export interface SiteMapData { width: number; height: number; land: string[]; points: number[][] }

export function SiteMap({ map, label, className }: { map: SiteMapData; label: string; className?: string }) {
  return (
    <svg viewBox={`0 0 ${map.width} ${map.height}`} role="img" aria-label={label} className={cn('h-auto w-full rounded-xl bg-[color-mix(in_oklab,var(--chart-1)_6%,var(--background))]', className)}>
      {map.land.map((d, i) => <path key={i} d={d} fill="var(--muted)" stroke="var(--background)" strokeWidth={1} />)}
      <g fill="var(--chart-1)" fillOpacity={0.55}>
        {map.points.map(([x, y], i) => <circle key={i} cx={x} cy={y} r={1.6} />)}
      </g>
    </svg>
  )
}
