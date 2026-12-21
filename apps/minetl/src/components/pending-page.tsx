import { Link } from '@tanstack/react-router'
import { Button } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'

/** Shown by a page whose content is still being built on this branch. */
export function PendingPage({ title }: { title: string }) {
  return (
    <main className="mx-auto max-w-6xl px-4 py-24 md:px-6">
      <Empty>
        <EmptyHeader>
          <EmptyTitle>{title}</EmptyTitle>
          <EmptyDescription>This page is being rebuilt and returns shortly.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button asChild variant="outline">
            <Link to="/dossier/minetl">Back to minetl</Link>
          </Button>
        </EmptyContent>
      </Empty>
    </main>
  )
}
