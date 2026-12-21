// The ontology as an entity-relationship diagram: an entity is a table-like card (React Flow UI's database-schema
// node), a relation joins a foreign-key row to the key it references, and a focused entity grows pills for the
// vocabularies its fields draw on. A tree of the model sits beside it, with search. Laid out by ELK (layered, left to
// right, so the tree runs from site outwards). Loaded lazily, in the browser only; the reference below it on the page
// is the no-script fallback. How keys and cardinality are read from the model: ./ontology/model.ts.
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Background,
  Controls,
  type Edge,
  Handle,
  MarkerType,
  MiniMap,
  type Node,
  type NodeProps,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesInitialized,
  useNodesState,
  useReactFlow,
} from '@xyflow/react'
import ELK from 'elkjs/lib/elk-api.js'
import elkWorkerUrl from 'elkjs/lib/elk-worker.min.js?url'
import { Link } from '@tanstack/react-router'
import { XIcon } from 'lucide-react'
import '@xyflow/react/dist/style.css'
import { BaseNode } from '@/components/base-node'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ProvenanceChips } from '@/components/chips'
import { AttributeChecks, AttributeValues } from '@/components/ontology-reference'
import { type EntityData, type EntityNode, EntityNodeView } from '@/components/ontology/entity-node'
import { erModel, type ErModel, nodeSize, visibleFields } from '@/components/ontology/model'
import { ModelTree } from '@/components/ontology/tree'
import { familyOf } from '@/lib/families'
import { attributeAnchor, vocabularyPage } from '@/lib/links'
import type { Attribute, Entity, Ontology, VocabularySummary } from '@/lib/types'
import { cn } from '@/lib/utils'

type VocabData = { vocabulary: VocabularySummary; color: string }
type VocabNode = Node<VocabData, 'vocabulary'>
type AnyNode = EntityNode | VocabNode

const PILL = { width: 180, height: 34 }

function VocabNodeView({ data }: NodeProps<VocabNode>) {
  return (
    <BaseNode className="rounded-full border-2 bg-background shadow-sm" style={{ borderColor: data.color, width: PILL.width }}>
      <Handle type="target" position={Position.Left} className="!size-2 !border-0" style={{ background: data.color }} />
      <Link to="/dossier/minetl/$slug" params={{ slug: vocabularyPage(data.vocabulary.id) }} className="flex h-[30px] items-center justify-between gap-2 px-3 text-xs">
        <span className="truncate font-medium">{data.vocabulary.label}</span>
        <span className="tabular-nums text-muted-foreground">{data.vocabulary.terms}</span>
      </Link>
    </BaseNode>
  )
}

const nodeTypes = { entity: EntityNodeView, vocabulary: VocabNodeView }
// ELK runs in a Web Worker: its 1.6 MB layout engine stays off the main thread and out of the page's script.
const elk = new ELK({ workerUrl: elkWorkerUrl })

interface View {
  families: string[]
  expanded: Set<string>
  openEnums: Record<string, string[]>
  focus: string | null
  selected: { entity: string; attribute: string } | null
  match: string
}

function build(er: ErModel, v: View, on: Pick<EntityData, 'onToggle' | 'onEnum' | 'onPick'>) {
  const visible = [...er.entities.values()].filter((m) => v.families.includes(familyOf(m.entity.id).id))
  const ids = new Set(visible.map((m) => m.entity.id))
  const handles = new Map<string, string[]>(visible.map((m) => [m.entity.id, []]))
  const touches = (e: Edge) => v.focus !== null && (e.source === v.focus || e.target === v.focus)
  const edges: Edge[] = []
  for (const l of er.links) {
    if (!ids.has(l.from.entity) || !ids.has(l.to.entity)) continue
    handles.get(l.from.entity)!.push(`${l.from.field}:r`)
    handles.get(l.to.entity)!.push(`${l.to.field}:l`)
    const color = familyOf(l.from.entity).color
    const e: Edge = {
      id: l.relation.id,
      source: l.from.entity,
      sourceHandle: `${l.from.field}:r`,
      target: l.to.entity,
      targetHandle: `${l.to.field}:l`,
      type: 'smoothstep',
      label: l.cardinality,
      markerEnd: { type: MarkerType.ArrowClosed, color },
      labelStyle: { fontSize: 10, fontFamily: 'var(--font-mono, monospace)', fill: 'var(--muted-foreground)' },
      labelBgStyle: { fill: 'var(--background)' },
      labelBgPadding: [4, 2],
    }
    const lit = touches(e)
    e.animated = lit
    e.style = { stroke: color, strokeWidth: lit ? 2.5 : 1.5, opacity: v.focus && !lit ? 0.2 : 1 }
    edges.push(e)
  }
  const pills = new Map<string, VocabNode>()
  const focused = v.focus ? er.entities.get(v.focus) : undefined
  if (focused && ids.has(focused.entity.id)) {
    const color = familyOf(focused.entity.id).color
    for (const f of [...focused.pinned, ...visibleFields(focused, v.expanded.has(focused.entity.id))]) {
      if (!f.vocabulary) continue
      const id = `v:${f.vocabulary.id}`
      pills.set(id, { id, type: 'vocabulary', position: { x: 0, y: 0 }, data: { vocabulary: f.vocabulary, color } })
      handles.get(focused.entity.id)!.push(`${f.id}:r`)
      edges.push({ id: `${focused.entity.id}.${f.id}~${id}`, source: focused.entity.id, sourceHandle: `${f.id}:r`, target: id, style: { stroke: color, strokeDasharray: '4 3' } })
    }
  }
  const hits = (id: string) => {
    const m = er.entities.get(id)!
    return !v.match || m.entity.label.toLowerCase().includes(v.match) || [...m.pinned, ...m.fields].some((f) => f.id.toLowerCase().includes(v.match))
  }
  const neighbour = (id: string) => edges.some((e) => touches(e) && (e.source === id || e.target === id))
  const nodes: AnyNode[] = visible.map((m) => ({
    id: m.entity.id,
    type: 'entity',
    position: { x: 0, y: 0 },
    data: {
      model: m,
      expanded: v.expanded.has(m.entity.id),
      openEnums: v.openEnums[m.entity.id] ?? [],
      handles: handles.get(m.entity.id)!,
      focused: v.focus === m.entity.id,
      dimmed: (v.focus !== null && v.focus !== m.entity.id && !neighbour(m.entity.id)) || !hits(m.entity.id),
      selected: v.selected?.entity === m.entity.id ? v.selected.attribute : null,
      match: v.match,
      ...on,
    },
  }))
  return { nodes: [...nodes, ...pills.values()], edges }
}

async function layout(nodes: AnyNode[], edges: Edge[]) {
  const g = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.spacing.nodeNode': '36',
      'elk.layered.spacing.nodeNodeBetweenLayers': '110',
      'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
      'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
    },
    children: nodes.map((n) => ({
      id: n.id,
      ...(n.type === 'vocabulary' ? PILL : nodeSize(n.data.model, n.data.expanded, n.data.openEnums.length)),
    })),
    edges: edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  })
  const at = new Map((g.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]))
  return nodes.map((n) => ({ ...n, position: at.get(n.id) ?? n.position }))
}

function Graph({ ontology, families }: { ontology: Ontology; families: string[] }) {
  const er = useMemo(() => erModel(ontology), [ontology])
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  const [openEnums, setOpenEnums] = useState<Record<string, string[]>>({})
  const [focus, setFocus] = useState<string | null>(null)
  const [selected, setSelected] = useState<{ entity: string; attribute: string } | null>(null)
  const [match, setMatch] = useState('')
  const [treeOpen, setTreeOpen] = useState<string[]>([])
  const [nodes, setNodes, onNodesChange] = useNodesState<AnyNode>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const [moving, setMoving] = useState(false)
  const [laidOut, setLaidOut] = useState(0)
  const flow = useReactFlow()
  const initialised = useNodesInitialized()

  const onToggle = useCallback((id: string) => setExpanded((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n }), [])
  const onEnum = useCallback((entity: string, field: string) => setOpenEnums((o) => {
    const now = o[entity] ?? []
    return { ...o, [entity]: now.includes(field) ? now.filter((f) => f !== field) : [...now, field] }
  }), [])
  const onPick = useCallback((entity: string, attribute: string) => { setFocus(entity); setSelected({ entity, attribute }) }, [])

  // Structure (families, expanded nodes, open value lists, focus) lays the diagram out again; selection and search
  // only restyle it.
  const shapeKey = `${families.join(',')}|${[...expanded].join(',')}|${JSON.stringify(openEnums)}|${focus}`
  useEffect(() => {
    let live = true
    const g = build(er, { families, expanded, openEnums, focus, selected, match }, { onToggle, onEnum, onPick })
    void layout(g.nodes, g.edges).then((laid) => {
      if (!live) return
      setMoving(true)
      setNodes(laid)
      setEdges(g.edges)
      setLaidOut((n) => n + 1)
      setTimeout(() => setMoving(false), 450)
    })
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [er, shapeKey])

  useEffect(() => {
    const g = build(er, { families, expanded, openEnums, focus, selected, match }, { onToggle, onEnum, onPick })
    const data = new Map(g.nodes.map((n) => [n.id, n.data]))
    setNodes((ns) => ns.map((n) => (data.has(n.id) ? ({ ...n, data: data.get(n.id) } as AnyNode) : n)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, match])

  // After each layout, frame the focused entity and its neighbours, or everything.
  useEffect(() => {
    if (!initialised || !laidOut) return
    const t = setTimeout(() => {
      const near = focus ? edges.filter((e) => e.source === focus || e.target === focus).flatMap((e) => [e.source, e.target]) : []
      void flow.fitView(
        focus
          ? { nodes: [...new Set([focus, ...near])].map((id) => ({ id })), padding: 0.15, duration: 500, maxZoom: 1.1 }
          : { padding: 0.06, duration: laidOut > 1 ? 400 : 0 },
      )
    }, 80)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialised, laidOut])

  const focusEntity = useCallback((id: string) => {
    setFocus(id)
    setTreeOpen((o) => (o.includes(id) ? o : [...o, id]))
  }, [])
  const focusField = useCallback((entity: string, field: string) => {
    const m = er.entities.get(entity)
    if (m && m.fields.findIndex((f) => f.id === field) >= visibleFields(m, false).length) setExpanded((s) => new Set(s).add(entity))
    focusEntity(entity)
    if (m?.entity.attributes.some((a) => a.id === field)) setSelected({ entity, attribute: field })
  }, [er, focusEntity])

  const attr = useMemo(() => {
    if (!selected) return null
    const e = ontology.entities.find((x) => x.id === selected.entity)
    const a = e?.attributes.find((x) => x.id === selected.attribute)
    return e && a ? { e, a } : null
  }, [ontology, selected])

  const models = useMemo(() => [...er.entities.values()].filter((m) => families.includes(familyOf(m.entity.id).id)), [er, families])

  return (
    <div className="grid h-full min-h-0 md:grid-cols-[17rem_1fr]">
      <div className="hidden min-h-0 md:block">
        <ModelTree
          models={models}
          match={match}
          onMatch={setMatch}
          focus={focus}
          open={treeOpen}
          onOpen={(id, o) => setTreeOpen((t) => (o ? [...t, id] : t.filter((x) => x !== id)))}
          onEntity={focusEntity}
          onField={focusField}
        />
      </div>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={(_, n) => { if (n.type === 'entity') focusEntity(n.id) }}
        onPaneClick={() => { setFocus(null); setSelected(null) }}
        nodeTypes={nodeTypes}
        minZoom={0.15}
        maxZoom={1.75}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
        aria-label="Entity-relationship diagram of the ontology"
        className={cn(moving && '[&_.react-flow__node]:transition-transform [&_.react-flow__node]:duration-400 [&_.react-flow__node]:ease-out')}
      >
        <Background gap={24} />
        <Controls showInteractive={false} />
        <MiniMap pannable zoomable nodeColor={(n) => (n.type === 'entity' ? familyOf(n.id).color : 'var(--muted)')} style={{ width: 160, height: 110 }} className="max-md:!hidden" />
        <Panel position="top-left" className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border bg-background/90 px-3 py-1.5 text-[11px] text-muted-foreground backdrop-blur">
          <span className="flex items-center gap-1"><Badge className="h-4 px-1 text-[10px]">PK</Badge> identifier</span>
          <span className="flex items-center gap-1"><Badge variant="outline" className="h-4 px-1 text-[10px]">FK</Badge> reference</span>
          <span><span className="font-mono">1 : n</span> one to many</span>
          <span className="max-sm:hidden">Select an entity to see its vocabularies</span>
        </Panel>
        {attr ? <AttributePanel e={attr.e} a={attr.a} ontology={ontology} onClose={() => setSelected(null)} /> : null}
      </ReactFlow>
    </div>
  )
}

function AttributePanel({ e, a, ontology, onClose }: { e: Entity; a: Attribute; ontology: Ontology; onClose: () => void }) {
  return (
    <Panel position="top-right" className="nowheel w-80 max-w-[calc(100%-2rem)] rounded-lg border bg-background shadow-lg">
      <div className="flex items-start justify-between gap-2 border-b p-3">
        <div className="flex min-w-0 flex-col">
          <span className="text-xs text-muted-foreground">{e.label}</span>
          <span className="truncate font-mono text-sm font-medium">{a.id}</span>
        </div>
        <Button variant="ghost" size="icon-sm" onClick={onClose} aria-label="Close"><XIcon /></Button>
      </div>
      <dl className="grid grid-cols-[6rem_1fr] gap-x-3 gap-y-2 p-3 text-xs">
        <dt className="text-muted-foreground">Type</dt>
        <dd className="flex flex-wrap gap-1"><Badge variant="outline" className="font-mono font-normal">{a.type ?? 'n/a'}</Badge>{a.required ? <Badge>required</Badge> : null}</dd>
        <dt className="text-muted-foreground">How many</dt>
        <dd>{a.cardinality === 'many' ? 'any number' : a.cardinality === 'one' ? 'at most one' : 'not stated'}</dd>
        <dt className="text-muted-foreground">Values</dt>
        <dd><AttributeValues a={a} ontology={ontology} max={8} /></dd>
        <dt className="text-muted-foreground">Checked by</dt>
        <dd><AttributeChecks a={a} /></dd>
        <dt className="text-muted-foreground">Known as</dt>
        <dd><ProvenanceChips codes={a.provenance} /></dd>
        {a.standard ? (<><dt className="text-muted-foreground">Standard</dt><dd>{a.standard}</dd></>) : null}
        {a.note ? (<><dt className="text-muted-foreground">Note</dt><dd>{a.note}</dd></>) : null}
      </dl>
      <div className="border-t p-2">
        <Button asChild variant="link" size="sm"><a href={`#${attributeAnchor(e.id, a.id)}`}>In the reference</a></Button>
      </div>
    </Panel>
  )
}

export default function OntologyGraph(props: { ontology: Ontology; families: string[] }) {
  return (
    <ReactFlowProvider>
      <Graph {...props} />
    </ReactFlowProvider>
  )
}
