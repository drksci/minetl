// One icon and one colour per kind of thing, used on every card, crumb and chip, so a reader learns them once.
// Colours are drksci's pens through shadcn's chart variables (validated as a categorical set; see families.ts).
import { BookOpenIcon, DatabaseIcon, LandmarkIcon, PackageIcon, ShapesIcon, ShieldCheckIcon, TableIcon, TagIcon, WandSparklesIcon, type LucideIcon } from 'lucide-react'

export type ElementKind = 'source' | 'publisher' | 'dataset' | 'table' | 'ontology' | 'vocabulary' | 'term' | 'rule' | 'check'

export const KIND: Record<ElementKind, { label: string; icon: LucideIcon; color: string }> = {
  source: { label: 'Source', icon: DatabaseIcon, color: 'var(--chart-1)' },
  publisher: { label: 'Publisher', icon: LandmarkIcon, color: 'var(--chart-1)' },
  dataset: { label: 'Dataset', icon: PackageIcon, color: 'var(--chart-3)' },
  table: { label: 'Table', icon: TableIcon, color: 'var(--chart-3)' },
  ontology: { label: 'Model', icon: ShapesIcon, color: 'var(--chart-5)' },
  vocabulary: { label: 'Vocabulary', icon: BookOpenIcon, color: 'var(--chart-4)' },
  term: { label: 'Term', icon: TagIcon, color: 'var(--chart-4)' },
  rule: { label: 'Rule', icon: WandSparklesIcon, color: 'var(--chart-2)' },
  check: { label: 'Check', icon: ShieldCheckIcon, color: 'var(--status-live)' },
}
