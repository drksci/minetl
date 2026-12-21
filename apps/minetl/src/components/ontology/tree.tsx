// The model as a tree beside the diagram: entities > fields > vocabularies, with search. Selecting an entry focuses
// its entity in the diagram; a field also opens its detail.
import { useMemo } from 'react'
import { Link } from '@tanstack/react-router'
import { ChevronRightIcon, SearchIcon } from 'lucide-react'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { ScrollArea } from '@/components/ui/scroll-area'
import { familyOf } from '@/lib/families'
import { vocabularyPage } from '@/lib/links'
import { cn } from '@/lib/utils'
import type { EntityModel, Field } from './model'

function Mark({ text, match }: { text: string; match: string }) {
  const i = match ? text.toLowerCase().indexOf(match) : -1
  if (i < 0) return <>{text}</>
  return (
    <>
      {text.slice(0, i)}
      <mark className="rounded-sm bg-chart-2/25 text-foreground">{text.slice(i, i + match.length)}</mark>
      {text.slice(i + match.length)}
    </>
  )
}

export function ModelTree({
  models,
  match,
  onMatch,
  focus,
  open,
  onOpen,
  onEntity,
  onField,
}: {
  models: EntityModel[]
  match: string
  onMatch: (q: string) => void
  focus: string | null
  open: string[]
  onOpen: (entity: string, open: boolean) => void
  onEntity: (entity: string) => void
  onField: (entity: string, field: string) => void
}) {
  const shown = useMemo(() => {
    return models
      .map((m) => {
        const all: Field[] = [...m.pinned, ...m.fields]
        const hit = (s: string) => !match || s.toLowerCase().includes(match)
        const fields = all.filter((f) => hit(f.id) || (f.vocabulary && hit(f.vocabulary.label)))
        const entityHit = hit(m.entity.label) || hit(m.entity.id)
        return { m, fields: entityHit ? all : fields, visible: entityHit || fields.length > 0 }
      })
      .filter((x) => x.visible)
  }, [models, match])

  return (
    <div className="flex h-full min-h-0 flex-col border-r bg-background">
      <div className="relative border-b p-2">
        <SearchIcon className="pointer-events-none absolute top-1/2 left-4 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input value={match} onChange={(e) => onMatch(e.target.value.toLowerCase())} placeholder="Find an entity, field or vocabulary" aria-label="Find in the model" className="h-8 pl-7 text-xs" />
      </div>
      <ScrollArea className="min-h-0 flex-1">
        <ul className="flex flex-col p-1 text-sm">
          {shown.map(({ m, fields }) => {
            const family = familyOf(m.entity.id)
            const isOpen = open.includes(m.entity.id) || (match.length > 0 && fields.length > 0)
            const vocabularies = [...new Map(fields.filter((f) => f.vocabulary).map((f) => [f.vocabulary!.id, f.vocabulary!])).values()]
            return (
              <li key={m.entity.id}>
                <Collapsible open={isOpen} onOpenChange={(o) => onOpen(m.entity.id, o)}>
                  <div className={cn('flex items-center rounded-md hover:bg-muted', focus === m.entity.id && 'bg-muted')}>
                    <CollapsibleTrigger className="flex size-7 items-center justify-center text-muted-foreground" aria-label={`${isOpen ? 'Collapse' : 'Expand'} ${m.entity.label}`}>
                      <ChevronRightIcon className={cn('size-3.5 transition-transform', isOpen && 'rotate-90')} />
                    </CollapsibleTrigger>
                    <button type="button" onClick={() => onEntity(m.entity.id)} className="flex flex-1 items-center gap-2 py-1.5 pr-2 text-left">
                      <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: family.color }} />
                      <span className="flex-1 truncate font-medium"><Mark text={m.entity.label} match={match} /></span>
                      <span className="text-xs tabular-nums text-muted-foreground">{m.entity.attributes.length}</span>
                    </button>
                  </div>
                  <CollapsibleContent>
                    <ul className="ml-[13px] flex flex-col border-l py-1 pl-2">
                      {fields.map((f) => (
                        <li key={`${f.fk?.relation.id ?? ''}${f.id}`}>
                          <button type="button" onClick={() => onField(m.entity.id, f.id)} className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs hover:bg-muted">
                            <span className={cn('flex-1 truncate font-mono', f.implied && 'italic text-muted-foreground')}><Mark text={f.id} match={match} /></span>
                            <span className="shrink-0 text-muted-foreground">{f.pk ? 'PK' : f.fk ? 'FK' : f.key ? 'KEY' : f.type}</span>
                          </button>
                        </li>
                      ))}
                      {vocabularies.length ? (
                        <li className="mt-1 px-2 pt-1 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Vocabularies</li>
                      ) : null}
                      {vocabularies.map((v) => (
                        <li key={v.id}>
                          <Link to="/dossier/minetl/$slug" params={{ slug: vocabularyPage(v.id) }} className="flex items-center gap-2 rounded px-2 py-1 text-xs hover:bg-muted">
                            <span className="flex-1 truncate"><Mark text={v.label} match={match} /></span>
                            <span className="tabular-nums text-muted-foreground">{v.terms}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </CollapsibleContent>
                </Collapsible>
              </li>
            )
          })}
          {shown.length === 0 ? <li className="px-3 py-6 text-center text-xs text-muted-foreground">Nothing in the model matches.</li> : null}
        </ul>
      </ScrollArea>
    </div>
  )
}
