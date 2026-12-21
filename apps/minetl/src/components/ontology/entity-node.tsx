// An entity as a table-like card: React Flow UI's database-schema node, a row per field with its type and badges.
// Key and reference rows carry handles, so relations join field to field.
import { Fragment } from 'react'
import { type Node, type NodeProps, Position } from '@xyflow/react'
import { Link } from '@tanstack/react-router'
import { ChevronDownIcon, ChevronRightIcon } from 'lucide-react'
import { BaseHandle } from '@/components/base-handle'
import { DatabaseSchemaNode, DatabaseSchemaNodeBody, DatabaseSchemaTableCell, DatabaseSchemaTableRow } from '@/components/database-schema-node'
import { TableCell } from '@/components/ui/table'
import { Badge } from '@/components/ui/badge'
import { familyOf } from '@/lib/families'
import { termPage, vocabularyPage } from '@/lib/links'
import { cn } from '@/lib/utils'
import { COLLAPSED_FIELDS, type EntityModel, type Field, NODE_W, visibleFields } from './model'

export interface EntityData extends Record<string, unknown> {
  model: EntityModel
  expanded: boolean
  /** Fields whose values are shown. */
  openEnums: string[]
  /** Handle ids edges use: `<field>:l` and `<field>:r`. */
  handles: string[]
  focused: boolean
  dimmed: boolean
  selected: string | null
  match: string
  onToggle: (entity: string) => void
  onEnum: (entity: string, field: string) => void
  onPick: (entity: string, field: string) => void
}
export type EntityNode = Node<EntityData, 'entity'>

const tiny = 'h-4 rounded-sm px-1 text-[10px] leading-none font-medium'

function Badges({ f }: { f: Field }) {
  const a = f.attribute
  return (
    <span className="flex justify-end gap-1">
      {f.pk ? <Badge className={tiny}>PK</Badge> : null}
      {f.key ? <Badge variant="outline" className={tiny}>KEY</Badge> : null}
      {f.fk ? <Badge variant="outline" className={tiny}>FK</Badge> : null}
      {a?.required && !f.pk && !f.key ? <Badge variant="secondary" className={tiny}>REQ</Badge> : null}
      {f.vocabulary ? <Badge variant="secondary" className={tiny}>ENUM</Badge> : null}
      {a?.unit ? <Badge variant="outline" className={cn(tiny, 'font-mono')}>{a.unit}</Badge> : null}
      {a?.facet_edges ? <Badge variant="outline" className={tiny}>RANGE</Badge> : null}
    </span>
  )
}

function Row({ f, data }: { f: Field; data: EntityData }) {
  const entity = data.model.entity.id
  const open = data.openEnums.includes(f.id)
  const hit = data.match && f.id.toLowerCase().includes(data.match)
  const has = (side: 'l' | 'r') => data.handles.includes(`${f.id}:${side}`)
  return (
    <Fragment>
      <DatabaseSchemaTableRow className={cn('h-[30px] border-b-0 hover:bg-muted/60', data.selected === f.id && 'bg-muted', hit && 'bg-chart-2/15')}>
        <DatabaseSchemaTableCell className="w-full max-w-0 p-0 pl-3">
          {has('l') ? <BaseHandle type="target" position={Position.Left} id={`${f.id}:l`} className="!size-2" /> : null}
          <span className="flex min-w-0 items-center gap-1">
            {f.vocabulary ? (
              <button type="button" className="nodrag text-muted-foreground hover:text-foreground" onClick={() => data.onEnum(entity, f.id)} aria-expanded={open} aria-label={`${open ? 'Hide' : 'Show'} the values of ${f.id}`}>
                {open ? <ChevronDownIcon className="size-3" /> : <ChevronRightIcon className="size-3" />}
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => f.attribute && data.onPick(entity, f.id)}
              disabled={!f.attribute}
              title={f.implied ? `Implied by the model${f.fk ? ` (relation ${f.fk.relation.id})` : ''}` : f.attribute?.note ?? undefined}
              className={cn('nodrag truncate text-left font-mono', f.pk && 'font-semibold', f.implied && 'italic text-muted-foreground', !f.attribute && 'cursor-default')}
            >
              {f.fk?.self ? f.fk.relation.roles.join(' · ') || f.id : f.id}
            </button>
          </span>
        </DatabaseSchemaTableCell>
        <DatabaseSchemaTableCell className="p-0 px-2 text-right font-mono text-muted-foreground">{f.type}</DatabaseSchemaTableCell>
        <DatabaseSchemaTableCell className="p-0 pr-3">
          <Badges f={f} />
          {has('r') ? <BaseHandle type="source" position={Position.Right} id={`${f.id}:r`} className="!size-2" /> : null}
        </DatabaseSchemaTableCell>
      </DatabaseSchemaTableRow>
      {open && f.vocabulary ? (
        <DatabaseSchemaTableRow className="border-b-0 hover:bg-transparent">
          <TableCell className="max-w-0 px-3 pt-0 pb-2 whitespace-normal" colSpan={3}>
            <span className="nodrag flex flex-wrap gap-1">
              {f.vocabulary.codes.map((c) => (
                <Badge key={c.code} variant="outline" asChild className="font-mono text-[10px] font-normal">
                  <Link to="/dossier/minetl/$slug" params={{ slug: termPage(f.vocabulary!.id, c.code) }} title={c.label}>{c.code}</Link>
                </Badge>
              ))}
              {f.vocabulary.terms > f.vocabulary.codes.length ? (
                <Badge variant="secondary" asChild className="text-[10px] font-normal">
                  <Link to="/dossier/minetl/$slug" params={{ slug: vocabularyPage(f.vocabulary.id) }}>{`all ${f.vocabulary.terms}`}</Link>
                </Badge>
              ) : null}
            </span>
          </TableCell>
        </DatabaseSchemaTableRow>
      ) : null}
    </Fragment>
  )
}

export function EntityNodeView({ data }: NodeProps<EntityNode>) {
  const { model, expanded, focused, dimmed } = data
  const family = familyOf(model.entity.id)
  const rest = visibleFields(model, expanded)
  const hidden = model.fields.length - rest.length
  return (
    <div style={{ ['--family' as string]: family.color }}>
    <DatabaseSchemaNode
      className={cn('overflow-hidden shadow-sm transition-opacity duration-300', dimmed && 'opacity-35', focused && 'shadow-xl ring-2 ring-(--family)')}
    >
      <div style={{ width: NODE_W }}>
        <header className="flex items-center gap-2 px-3 py-2.5 text-white" style={{ background: family.color }}>
          <h3 className="flex-1 truncate text-sm font-semibold">{model.entity.label}</h3>
          <span className="text-xs tabular-nums opacity-85">{model.entity.attributes.length} fields</span>
        </header>
        <DatabaseSchemaNodeBody>
          {model.pinned.map((f) => <Row key={`p:${f.id}`} f={f} data={data} />)}
        </DatabaseSchemaNodeBody>
        {rest.length ? (
          <div className={cn('border-t', expanded && 'nowheel max-h-[420px] overflow-y-auto')}>
            <DatabaseSchemaNodeBody>{rest.map((f) => <Row key={f.id} f={f} data={data} />)}</DatabaseSchemaNodeBody>
          </div>
        ) : null}
        {model.fields.length > COLLAPSED_FIELDS ? (
          <button
            type="button"
            onClick={() => data.onToggle(model.entity.id)}
            className="nodrag flex h-[34px] w-full items-center justify-center gap-1 border-t text-xs text-muted-foreground hover:bg-muted/60 hover:text-foreground"
          >
            {expanded ? 'Show fewer fields' : `Show ${hidden} more fields`}
          </button>
        ) : null}
      </div>
    </DatabaseSchemaNode>
    </div>
  )
}
