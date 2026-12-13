// The explorer as a client route: its shell is prerendered (ssr: false renders no component on the
// server), its code is a separate chunk, and the facet file is loaded by a worker.
import { createFileRoute, lazyRouteComponent } from '@tanstack/react-router'
import { validateExploreSearch } from '../explore/search'

export const Route = createFileRoute('/dossier-ama-explore')({
  ssr: false,
  validateSearch: validateExploreSearch,
  head: () => ({ meta: [{ title: 'Explore: Abandoned Mines Atlas' }] }),
  component: lazyRouteComponent(() => import('../explore/Explorer')),
  pendingComponent: () => <main>Digging up…</main>,
})
