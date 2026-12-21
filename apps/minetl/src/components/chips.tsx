import { Link } from '@tanstack/react-router'
import { Badge } from '@/components/ui/badge'
import { termPage, vocabularyPage } from '@/lib/links'
import type { EnumValue } from '@/lib/types'

/** A vocabulary's terms as chips, the first few shown and the rest counted, each linking to its term. */
export function EnumChips({ vocabulary, values, max = 6, total }: { vocabulary: string; values: EnumValue[]; max?: number; total?: number }) {
  const shown = values.slice(0, max)
  const more = (total ?? values.length) - shown.length
  const slug = vocabularyPage(vocabulary)
  return (
    <div className="flex flex-wrap gap-1">
      {shown.map((v) => (
        <Badge key={v.code} variant="outline" asChild className="font-mono font-normal">
          <Link to="/dossier/minetl/$slug" params={{ slug: termPage(vocabulary, v.code) }} title={v.label}>{v.code}</Link>
        </Badge>
      ))}
      {more > 0 ? (
        <Badge variant="secondary" asChild className="font-normal">
          <Link to="/dossier/minetl/$slug" params={{ slug }}>{`+${more} more`}</Link>
        </Badge>
      ) : null}
    </div>
  )
}

const PROVENANCE_TITLE: Record<string, string> = { source: 'stated by the publisher', derived: "read from the publisher's text", inferred: 'estimated' }

export function ProvenanceChips({ codes }: { codes: string[] }) {
  if (!codes.length) return null
  return (
    <span className="font-mono text-xs whitespace-nowrap">
      {codes.map((c, i) => (
        <span key={c} title={PROVENANCE_TITLE[c]}>{i ? <span className="text-muted-foreground"> · </span> : null}{c}</span>
      ))}
    </span>
  )
}
