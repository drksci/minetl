import { Link } from '@tanstack/react-router'
import { Button } from '@/components/ui/button'
import { Wordmark } from '@/components/wordmark'
import { GITHUB } from '@/lib/links'

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-40 border-b bg-background/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-4 md:px-6">
        <Link to="/dossier/minetl" className="mr-auto text-lg" aria-label="minetl home">
          <Wordmark />
        </Link>
        <nav className="flex items-center gap-1" aria-label="Main">
          <Button variant="ghost" size="sm" asChild className="max-sm:hidden">
            <Link to="/dossier/minetl" hash="sources">Sources</Link>
          </Button>
          <Button variant="ghost" size="sm" asChild>
            <Link to="/dossier/minetl/ontology" activeProps={{ 'aria-current': 'page' }}>Ontology</Link>
          </Button>
          <Button variant="ghost" size="sm" asChild>
            <Link to="/dossier/minetl" hash="datasets">Datasets</Link>
          </Button>
          <Button variant="ghost" size="sm" asChild>
            <a href={GITHUB}>GitHub</a>
          </Button>
        </nav>
      </div>
    </header>
  )
}
