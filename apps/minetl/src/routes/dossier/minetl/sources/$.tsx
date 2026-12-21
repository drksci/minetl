import { createFileRoute } from '@tanstack/react-router'
import { PendingPage } from '@/components/pending-page'

export const Route = createFileRoute('/dossier/minetl/sources/$')({ component: () => <PendingPage title="Source" /> })
