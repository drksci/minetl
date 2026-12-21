import { Link } from '@tanstack/react-router'
import { Facts, PageHeader } from '@/components/page-header'
import { PageShell } from '@/components/section'
import { attributeAnchor, vocabularyPage } from '@/lib/links'
import type { Json, TermDoc } from '@/lib/types'

const show = (v: Json) => (v === null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v))

export function TermPage({ doc: { term, vocabulary } }: { doc: TermDoc }) {
  const urn = `urn:minetl:term:${vocabulary.urn_id}/${term.code.toLowerCase().replaceAll('_', '-')}`
  const vocabularySlug = vocabularyPage(vocabulary.urn_id)
  return (
    <PageShell>
      <PageHeader
        crumbs={[{ label: 'minetl', to: '/dossier/minetl' }, { label: 'Ontology', to: '/dossier/minetl/ontology' }, { label: vocabulary.label, to: `/dossier/minetl/${vocabularySlug}` }, { label: term.label }]}
        title={term.label}
        urn={urn}
      >
        {term.description ? <p className="max-w-2xl text-lg text-muted-foreground">{term.description}</p> : null}
        <Facts
          items={[
            ['Code', <span key="c" className="font-mono">{term.code}</span>],
            ['Vocabulary', <Link key="v" to="/dossier/minetl/$slug" params={{ slug: vocabularySlug }} className="underline underline-offset-4">{vocabulary.label}</Link>],
            ...(term.group ? [['Group', term.group] as [string, string]] : []),
            ['Used by', <span key="u" className="flex flex-col gap-1">{vocabulary.used_by.map((u) => {
              const [entity = '', attribute = ''] = u.split('.')
              return <Link key={u} to="/dossier/minetl/ontology" hash={attributeAnchor(entity, attribute)} className="font-mono text-xs underline underline-offset-4">{u}</Link>
            })}</span>],
            ...Object.entries(term.extra).map(([k, v]) => [k.replaceAll('_', ' '), show(v)] as [string, string]),
          ]}
        />
      </PageHeader>
    </PageShell>
  )
}
