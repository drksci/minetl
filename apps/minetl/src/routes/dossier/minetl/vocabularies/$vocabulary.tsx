import { createFileRoute, Link, notFound } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { Badge } from '@/components/ui/badge'
import { DataTable } from '@/components/data-table'
import { Facts, PageHeader } from '@/components/page-header'
import { PageShell, Section } from '@/components/section'
import { getVocabulary } from '@/lib/content.functions'
import { attributeAnchor, termAnchor } from '@/lib/links'
import type { Term } from '@/lib/types'

export const Route = createFileRoute('/dossier/minetl/vocabularies/$vocabulary')({
  loader: async ({ params }) => {
    const v = await getVocabulary({ data: params.vocabulary })
    if (!v) throw notFound()
    return v
  },
  head: ({ loaderData }) => ({
    meta: loaderData ? [{ title: `${loaderData.label} · minetl vocabulary` }, { name: 'description', content: loaderData.description ?? `${loaderData.label}: the terms of a minetl vocabulary.` }] : [],
  }),
  component: VocabularyPage,
})

const columns: ColumnDef<Term>[] = [
  {
    id: 'code',
    header: 'Code',
    accessorKey: 'code',
    enableSorting: true,
    cell: ({ row }) => <a href={`#${termAnchor(row.original.code)}`} className="font-mono text-sm underline-offset-4 hover:underline">{row.original.code}</a>,
  },
  { id: 'label', header: 'Label', accessorKey: 'label', enableSorting: true, meta: { cellClassName: 'font-medium whitespace-normal' } },
  {
    id: 'description',
    header: 'Definition',
    accessorFn: (t) => `${t.description ?? ''} ${Object.values(t.extra).join(' ')}`,
    meta: { className: 'max-md:hidden', cellClassName: 'whitespace-normal min-w-64' },
    cell: ({ row }) => {
      const extra = Object.entries(row.original.extra).filter(([, v]) => v !== null && typeof v !== 'object')
      return (
        <div className="flex flex-col gap-1.5">
          {row.original.description ? <span>{row.original.description}</span> : <span className="text-muted-foreground">No definition</span>}
          {extra.length ? (
            <span className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
              {extra.map(([k, v]) => (
                <span key={k}>{k.replaceAll('_', ' ')}: <span className="font-mono">{String(v)}</span></span>
              ))}
            </span>
          ) : null}
        </div>
      )
    },
  },
  {
    id: 'group',
    header: 'Group',
    accessorFn: (t) => t.group ?? '',
    enableSorting: true,
    cell: ({ row }) => (row.original.group ? <Badge variant="secondary" className="font-normal">{row.original.group}</Badge> : null),
  },
]

function VocabularyPage() {
  const v = Route.useLoaderData()
  const groups = new Set(v.terms.map((t) => t.group).filter(Boolean))
  return (
    <PageShell>
      <PageHeader crumbs={[{ label: 'minetl', to: '/dossier/minetl' }, { label: 'Ontology', to: '/dossier/minetl/ontology' }, { label: v.label }]} title={v.label} urn={`urn:minetl:vocabulary:${v.urn_id}`}>
        {v.description ? <p className="max-w-2xl text-lg text-muted-foreground">{v.description}</p> : null}
        <Facts
          items={[
            ['Terms', v.terms.length],
            ['Groups', groups.size || 'none'],
            ['Version', v.version ?? 'unversioned'],
            ['Source file', <code key="f" className="font-mono text-xs">catalog/ontology/{v.id}.yaml</code>],
            ['Used by', v.used_by.length ? (
              <span key="u" className="flex flex-wrap gap-x-2">
                {v.used_by.map((u) => {
                  const [entity = '', attribute = ''] = u.split('.')
                  return <Link key={u} to="/dossier/minetl/ontology" hash={attributeAnchor(entity, attribute)} className="font-mono text-xs underline underline-offset-4">{u}</Link>
                })}
              </span>
            ) : 'no attribute yet'],
          ]}
        />
        {v.group?.label ? <p className="text-sm text-muted-foreground"><span className="font-medium text-foreground">{v.group.label}</span>: {v.group.description}</p> : null}
      </PageHeader>
      <Section title="Terms" lead="Each term's code is what the data holds; the label is what a reader sees.">
        <DataTable noun="terms" columns={groups.size ? columns : columns.filter((c) => c.id !== 'group')} data={v.terms} search="Search terms" rowId={(t) => termAnchor(t.code)} />
      </Section>
    </PageShell>
  )
}
