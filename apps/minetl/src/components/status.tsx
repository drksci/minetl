import type { Status } from '@/lib/manifest'
import { cn } from '@/lib/utils'

export const STATUS_LABEL: Record<Status, string> = { live: 'Live', in_progress: 'In progress', planned: 'Planned', failed: 'Failed' }
/** Live first, then work under way, then failures, then the plan. */
export const STATUS_ORDER: Record<Status, number> = { live: 0, in_progress: 1, failed: 2, planned: 3 }

const DOT: Record<Status, string> = {
  live: 'bg-status-live',
  in_progress: 'bg-status-progress',
  failed: 'bg-status-failed',
  planned: 'border border-muted-foreground/60',
}

export function StatusDot({ status, className }: { status: Status; className?: string }) {
  return <span aria-hidden className={cn('inline-block size-2 shrink-0 rounded-full', DOT[status], className)} />
}

export function StatusLabel({ status, className }: { status: Status; className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2 whitespace-nowrap', className)}>
      <StatusDot status={status} />
      {STATUS_LABEL[status]}
    </span>
  )
}
