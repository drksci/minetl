// The universe of discourse as a graph: entities are nodes (React Flow, with React Flow UI's shadcn node components),
// relations are edges, and an expanded entity lists its attributes and grows edges to the vocabularies they draw on.
// Laid out by ELK (layered). Loaded lazily, in the browser only; the reference below it is the no-script fallback.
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
  useNodesState,
  useEdgesState,
  useNodesInitialized,
  useReactFlow,
} from '@xyflow/react'
import ELK from 'elkjs/lib/elk-api.js'
import elkWorkerUrl from 'elkjs/lib/elk-worker.min.js?url'
import { ChevronDownIcon, ChevronRightIcon, XIcon } from 'lucide-react'
import '@xyflow/react/dist/style.css'
import { BaseNode, BaseNodeContent, BaseNodeHeader, BaseNodeHeaderTitle } from '@/components/base-node'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ProvenanceChips } from '@/components/chips'
import { AttributeChecks, AttributeValues } from '@/components/ontology-reference'
import { familyOf } from '@/lib/families'
import { attributeAnchor } from '@/lib/links'
import type { Attribute, Entity, Ontology, VocabularySummary } from '@/lib/types'
import { cn } from '@/lib/utils'

type EntityData = { entity: Entity; expanded: boolean; selected: string | null; onToggle: (id: string) => void; onPick: (entity: string, attribute: string) => void }
type VocabData = { vocabulary: VocabularySummary }
type EntityNode = Node<EntityData, 'entity'>
type VocabNode = Node<VocabData, 'vocabulary'>

const ROW = 26
const MAX_ROWS = 14
const W_ENTITY = 280
const W_VOCAB = 190

function size(n: EntityNode | VocabNode): { width: number; height: number } {
  if (n.type === 'vocabulary') return { width: W_VOCAB, height: 44 }
  const d = n.data as EntityData
  return { width: W_ENTITY, height: d.expanded ? 56 + Math.min(d.entity.attributes.length, MAX_ROWS) * ROW + 12 : 64 }
}

function EntityNodeView({ data }: NodeProps<EntityNode>) {
  const { entity, expanded, selected, onToggle, onPick } = data
  const family = familyOf(entity.id)
  return (
    <BaseNode className="w-[280px] overflow-hidden">
      <Handle type="target" position={Position.Left} className="!bg-muted-foreground" />
      <span aria-hidden className="absolute inset-x-0 top-0 h-1" style={{ background: family.color }} />
      <BaseNodeHeader className="pt-3">
        <button type="button" className="flex flex-1 items-center gap-2 text-left" onClick={() => onToggle(entity.id)} aria-expanded={expanded}>
          {expanded ? <ChevronDownIcon className="size-4 text-muted-foreground" /> : <ChevronRightIcon className="size-4 text-muted-foreground" />}
          <BaseNodeHeaderTitle className="text-sm">{entity.label}</BaseNodeHeaderTitle>
          <span className="text-xs text-muted-foreground tabular-nums">{entity.attributes.length}</span>
        </button>
      </BaseNodeHeader>
      {expanded ? (
        <BaseNodeContent className="nowheel nodrag max-h-[376px] gap-0 overflow-y-auto px-1 pt-1 pb-2">
          {entity.attributes.map((a) => (
            <button
              key={a.id}
              type="button"
              onClick={() => onPick(entity.id, a.id)}
              className={cn('flex h-[26px] shrink-0 items-center justify-between gap-2 rounded px-2 text-left text-xs hover:bg-muted', selected === a.id && 'bg-muted')}
            >
              <span className="truncate font-mono">{a.id}</span>
              <span className="shrink-0 text-muted-foreground">{a.vocabulary ? 'term' : a.type}{a.cardinality === 'many' ? '[]' : ''}</span>
            </button>
          ))}
        </BaseNodeContent>
      ) : (
        <p className="px-3 pb-3 text-xs text-muted-foreground">{family.label}</p>
      )}
      <Handle type="source" position={Position.Right} className="!bg-muted-foreground" />
    </BaseNode>
  )
}

function VocabNodeView({ data }: NodeProps<VocabNode>) {
  return (
    <BaseNode className="w-[190px] border-dashed">
      <Handle type="target" position={Position.Left} className="!bg-muted-foreground" />
      <div className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
        <span className="truncate font-medium">{data.vocabulary.label}</span>
        <span className="text-muted-foreground tabular-nums">{data.vocabulary.terms}</span>
      </div>
    </BaseNode>
  )
}

const nodeTypes = { entity: EntityNodeView, vocabulary: VocabNodeView }
// ELK runs in a Web Worker: its 1.6 MB layout engine stays off the main thread and out of the page's script.
const elk = new ELK({ workerUrl: elkWorkerUrl })

function build(o: Ontology, families: string[], expanded: Set<string>, selected: { entity: string; attribute: string } | null, onToggle: EntityData['onToggle'], onPick: EntityData['onPick']) {
  const visible = o.entities.filter((e) => families.includes(familyOf(e.id).id))
  const ids = new Set(visible.map((e) => e.id))
  const nodes: (EntityNode | VocabNode)[] = visible.map((e) => ({
    id: e.id, type: 'entity', position: { x: 0, y: 0 },
    data: { entity: e, expanded: expanded.has(e.id), selected: selected?.entity === e.id ? selected.attribute : null, onToggle, onPick },
  }))
  const edges: Edge[] = o.relations
    .filter((r) => r.from !== r.to && ids.has(r.from) && ids.has(r.to))
    .map((r) => ({
      id: r.id, source: r.from, target: r.to, label: r.roles.length ? r.roles.slice(0, 2).join(', ') + (r.roles.length > 2 ? '…' : '') : r.roles_vocabulary ?? undefined,
      markerEnd: { type: MarkerType.ArrowClosed }, style: { stroke: 'var(--muted-foreground)' },
      labelStyle: { fontSize: 11, fill: 'var(--muted-foreground)' }, labelBgStyle: { fill: 'var(--background)' },
    }))
  const vocabs = new Map<string, VocabularySummary>()
  for (const e of visible) {
    if (!expanded.has(e.id)) continue
    const color = familyOf(e.id).color
    for (const a of e.attributes) {
      if (!a.vocabulary) continue
      const v = o.vocabularies.find((x) => x.id === a.vocabulary)
      if (!v) continue
      vocabs.set(v.id, v)
      const id = `${e.id}~${v.id}`
      if (!edges.some((x) => x.id === id)) edges.push({ id, source: e.id, target: `v:${v.id}`, style: { stroke: color, strokeDasharray: '4 3' } })
    }
  }
  for (const v of vocabs.values()) nodes.push({ id: `v:${v.id}`, type: 'vocabulary', position: { x: 0, y: 0 }, data: { vocabulary: v } })
  return { nodes, edges }
}

async function layout(nodes: (EntityNode | VocabNode)[], edges: Edge[]) {
  const g = await elk.layout({
    id: 'root',
    layoutOptions: { 'elk.algorithm': 'layered', 'elk.direction': 'RIGHT', 'elk.spacing.nodeNode': '28', 'elk.layered.spacing.nodeNodeBetweenLayers': '72', 'elk.edgeRouting': 'SPLINES' },
    children: nodes.map((n) => ({ id: n.id, ...size(n) })),
    edges: edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  })
  const at = new Map((g.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]))
  return nodes.map((n) => ({ ...n, position: at.get(n.id) ?? n.position }))
}

function Graph({ ontology, families }: { ontology: Ontology; families: string[] }) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  const [selected, setSelected] = useState<{ entity: string; attribute: string } | null>(null)
  const [nodes, setNodes, onNodesChange] = useNodesState<EntityNode | VocabNode>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const flow = useReactFlow()
  const initialised = useNodesInitialized()
  const [laidOut, setLaidOut] = useState(0)
  // Fit once React Flow has measured the nodes of each new layout (the next frame, after the store has them).
  useEffect(() => {
    if (!initialised || !laidOut) return
    const t = setTimeout(() => void flow.fitView({ padding: 0.1, duration: laidOut > 1 ? 250 : 0 }), 120)
    return () => clearTimeout(t)
  }, [initialised, laidOut, flow])
  const onToggle = useCallback((id: string) => setExpanded((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n }), [])
  const onPick = useCallback((entity: string, attribute: string) => setSelected({ entity, attribute }), [])

  const familyKey = families.join(',')
  useEffect(() => {
    let live = true
    const g = build(ontology, families, expanded, selected, onToggle, onPick)
    layout(g.nodes, g.edges).then((laid) => {
      if (!live) return
      setNodes(laid)
      setEdges(g.edges)
      setLaidOut((n) => n + 1)
    })
    return () => { live = false }
    // selection changes only restyle rows; they do not need a new layout
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ontology, familyKey, expanded])

  useEffect(() => {
    setNodes((ns) => ns.map((n) => (n.type === 'entity' ? { ...n, data: { ...(n.data as EntityData), selected: selected?.entity === n.id ? selected.attribute : null } } : n)))
  }, [selected, setNodes])

  const attr = useMemo(() => {
    if (!selected) return null
    const e = ontology.entities.find((x) => x.id === selected.entity)
    const a = e?.attributes.find((x) => x.id === selected.attribute)
    return e && a ? { e, a } : null
  }, [ontology, selected])

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      nodeTypes={nodeTypes}
      fitView
      minZoom={0.2}
      maxZoom={1.75}
      nodesConnectable={false}
      proOptions={{ hideAttribution: true }}
      aria-label="Ontology graph"
    >
      <Background gap={24} />
      <Controls showInteractive={false} />
      <MiniMap pannable zoomable nodeColor={(n) => (n.type === 'entity' ? familyOf(n.id).color : 'var(--muted)')} style={{ width: 160, height: 110 }} className="max-md:!hidden" />
      <Panel position="top-left" className="rounded-md border bg-background/90 px-3 py-2 text-xs text-muted-foreground">
        Select an entity to list its attributes and vocabularies; select an attribute for its detail.
      </Panel>
      {attr ? <AttributePanel e={attr.e} a={attr.a} ontology={ontology} onClose={() => setSelected(null)} /> : null}
    </ReactFlow>
  )
}

function AttributePanel({ e, a, ontology, onClose }: { e: Entity; a: Attribute; ontology: Ontology; onClose: () => void }) {
  return (
    <Panel position="top-right" className="nowheel w-80 max-w-[calc(100%-2rem)] rounded-md border bg-background shadow-lg">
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
        <dt className="text-muted-foreground">Cardinality</dt>
        <dd>{a.cardinality === 'many' ? 'many (0..n)' : a.cardinality === 'one' ? 'one (0..1)' : 'n/a'}</dd>
        <dt className="text-muted-foreground">Values</dt>
        <dd><AttributeValues a={a} ontology={ontology} max={8} /></dd>
        <dt className="text-muted-foreground">Validation</dt>
        <dd><AttributeChecks a={a} /></dd>
        <dt className="text-muted-foreground">Provenance</dt>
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
