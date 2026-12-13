// Landing page: prerendered at build time to dossier-ama.html, complete without JavaScript.
// Its data comes from a JSON file written by the data side (here scripts/prepare-data.mjs stands in
// for Python), so the page needs no data processing in JavaScript.
import { Link, createFileRoute } from '@tanstack/react-router'
import summary from '../generated/summary.json'

export const Route = createFileRoute('/dossier-ama')({
  head: () => ({
    meta: [{ title: `Abandoned Mines Atlas: ${summary.n.toLocaleString('en-AU')} sites` }],
    links: [{ rel: 'canonical', href: 'https://drksci.com/dossier-ama' }],
  }),
  component: Landing,
})

function Landing() {
  return (
    <main>
      <h1>Abandoned Mines Atlas</h1>
      <p>
        {summary.n.toLocaleString('en-AU')} sites from open government data. Old workings are
        dangerous; positions can be wrong.
      </p>
      <p>
        <Link to="/dossier-ama-explore">Open the explorer</Link>
      </p>
      <h2>Regions</h2>
      <ul>
        {summary.regions.map((r) => (
          <li key={r.code}>
            <Link to="/dossier-ama-explore" search={{ a1: [r.code] }}>
              {r.name}
            </Link>{' '}
            {r.n.toLocaleString('en-AU')}
          </li>
        ))}
      </ul>
      <h2>Some sites</h2>
      <ul>
        {summary.sample.map((s) => (
          <li key={s.slug}>
            <a href={`/dossier-ama-${s.slug}`}>{s.name}</a>
          </li>
        ))}
      </ul>
    </main>
  )
}
