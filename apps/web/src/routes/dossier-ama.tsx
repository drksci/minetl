// The landing page: prerendered at build time to dossier-ama.html and complete without JavaScript.
// Its numbers are a JSON file written by `python -m ama.pages` (docs/SPEC-APP.md section 4); this
// file only renders them. The explorer is a route of the app (slice 3), reached by client navigation;
// its sources, data and about pages are the explorer's own (#/sources, #/data, #/about). Region and
// commodity pages are static files, so those stay plain links.
import { Link, createFileRoute } from '@tanstack/react-router'
import summary from '../../public/dossier-ama-assets/data/pages/summary.json'
import appCss from '../styles/app.css?url'

const nf = new Intl.NumberFormat('en-AU')
const CANONICAL = 'https://drksci.com/dossier-ama'

// Links made before the flat URLs (D69) reach this page, because /dossier-ama/ redirects here and a
// redirect keeps the #fragment. The old explorer kept its state in the hash; the explorer is now at
// /dossier-ama-explore. #/site/<id> opens that site there (slice 2 sends it to the site's own page);
// #/ and #/?query keep the query; #/sources, #/data and #/about are the explorer's own pages.
const FORWARD_OLD_HASH = `(function(){var h=location.hash;if(h.indexOf('#/')!==0)return;var r=h.slice(2),q=r.indexOf('?'),p=q<0?r:r.slice(0,q),qs=q<0?'':r.slice(q),m=/^site\\/([^\\/?]+)/.exec(p),to='/dossier-ama-explore';if(m)to+='?sel='+m[1];else if(p===''||p==='/')to+=qs;else to+=h;location.replace(to)})()`

export const Route = createFileRoute('/dossier-ama')({
  head: () => ({
    meta: [
      { title: 'Abandoned Mines Atlas' },
      { name: 'description', content: `${nf.format(summary.sites)} abandoned, closed and historic mine sites from open government data, on one map.` },
    ],
    links: [{ rel: 'stylesheet', href: appCss }, { rel: 'canonical', href: CANONICAL }],
    scripts: [{ children: FORWARD_OLD_HASH }],
  }),
  component: Landing,
})

function Landing() {
  return (
    <>
      <div className="notice" role="note">
        <b>Safety</b>
        <span>Old mine workings are dangerous and recorded positions can be wrong. Not for navigation or safety decisions.</span>
      </div>
      <header className="top">
        <a className="brand" href="/dossier-ama" aria-label="Abandoned Mines Atlas, home">
          <span className="brand-mark" aria-hidden="true">AMA</span>
          <span className="brand-name">Abandoned Mines Atlas</span>
        </a>
        <nav aria-label="Main">
          <Link to="/dossier-ama-explore">Explorer</Link>
          <Link to="/dossier-ama-explore" hash="/sources">Sources</Link>
          <Link to="/dossier-ama-explore" hash="/data">Data</Link>
          <Link to="/dossier-ama-explore" hash="/about">About</Link>
        </nav>
      </header>
      <main>
        <h1>Abandoned Mines Atlas</h1>
        <p className="lede">
          A map of abandoned, closed and historic mine sites, harmonised from open government datasets into one open dataset.
          Each site keeps its source records, licence and attribution, so you can see where every fact came from.
        </p>
        <Link className="cta" to="/dossier-ama-explore">Open the explorer</Link>

        <ul className="stats" aria-label="The atlas in numbers">
          <li><span className="n">{nf.format(summary.sites)}</span><span className="label">Sites on the map</span></li>
          <li><span className="n">{nf.format(summary.regions.length)}</span><span className="label">Regions</span></li>
          <li><span className="n">{nf.format(summary.sources)}</span><span className="label">Source datasets</span></li>
          <li><span className="n mono">{summary.edition}</span><span className="label">Edition</span></li>
        </ul>

        <h2>Regions</h2>
        <table className="regions">
          
          <tbody>
            {summary.regions.map((r) => (
              <tr key={r.code}>
                <th scope="row"><a href={`/dossier-ama-${r.slug}`}>{r.name}</a></th>
                <td>{nf.format(r.sites)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="note">
          Counts are the sites recorded in each region. The explorer opens on {summary.disused.label.toLowerCase()} sites:{' '}
          {summary.disused.members.slice(0, -1).join(', ').toLowerCase()} and {summary.disused.members.at(-1)?.toLowerCase()}.
          Remove its “{summary.disused.label}” filter to see every record.
        </p>

        <h2>Commodities</h2>
        {summary.groups.map((g) => (
          <section key={g.code} aria-label={g.label}>
            <h3>{g.label}</h3>
            <ul className="more">
              {g.commodities.map((c) => (
                <li key={c.slug}><a href={`/dossier-ama-${c.slug}`}>{c.name}</a> <span className="mono">{nf.format(c.sites)}</span></li>
              ))}
            </ul>
          </section>
        ))}

        <h2>The data</h2>
        <ul className="more">
          <li><Link to="/dossier-ama-explore" hash="/sources">Licences and sources</Link></li>
          <li><Link to="/dossier-ama-explore" hash="/data">Download the data</Link></li>
          <li><Link to="/dossier-ama-explore" hash="/about">About this atlas</Link></li>
        </ul>
      </main>
      <footer>
        <p>
          Mine sites and mineral occurrences harmonised from open government datasets, each CC BY 4.0; attribution for every source is on the{' '}
          <Link to="/dossier-ama-explore" hash="/sources">licences and sources</Link> page. Not for navigation or safety decisions: old workings are dangerous and positions can be wrong.{' '}
          <a href="https://drksci.com">drksci.com</a>
        </p>
      </footer>
    </>
  )
}
