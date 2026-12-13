import { Breadcrumbs, Chrome } from './Chrome'
import { path, type IndexPage } from '../lib/pages'

const nf = new Intl.NumberFormat('en-AU')

// A region, commodity or region-by-commodity page (docs/SPEC-APP.md section 3a). Every word on it
// came from the vocabularies, through the JSON; the list is 200 sites in name order.
export function IndexView({ p }: { p: IndexPage }) {
  return (
    <Chrome>
      <Breadcrumbs crumbs={p.crumbs} />
      <h1>{p.h1}</h1>
      <p className="lede">
        {nf.format(p.total)} recorded sites.
      </p>
      <a className="cta" href={p.explore}>Open in the explorer</a>

      {p.status && (
        <section aria-labelledby="by-status">
          <h2 id="by-status">By status</h2>
          <table className="regions">
            <tbody>
              {p.status.map((s) => (
                <tr key={s.label}><th scope="row">{s.label}</th><td>{nf.format(s.n)}</td></tr>
              ))}
              {p.disused && <tr><th scope="row">{p.disused.label} (closed, abandoned and rehabilitated together)</th><td>{nf.format(p.disused.n)}</td></tr>}
            </tbody>
          </table>
        </section>
      )}
      {p.depth && (
        <section aria-labelledby="by-depth">
          <h2 id="by-depth">By depth</h2>
          <table className="regions">
            <tbody>
              {p.depth.map((d) => (
                <tr key={d.label}><th scope="row">{d.label}</th><td>{nf.format(d.n)}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {p.children && p.children.length > 0 && (
        <section aria-labelledby="children">
          <h2 id="children">{p.children_title}</h2>
          <table className="regions">
            <tbody>
              {p.children.map((c) => (
                <tr key={c.slug}><th scope="row"><a href={path(c.slug)}>{c.label}</a></th><td>{nf.format(c.n)}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section aria-labelledby="sites">
        <h2 id="sites">Sites</h2>
        <ol className="sites">
          {p.rows.map(([href, name, status, commodities]) => (
            <li key={href}>
              <a href={href}>{name || 'Unnamed site'}</a>
              <span className="meta">{status}{commodities ? `, ${commodities}` : ''}</span>
            </li>
          ))}
        </ol>
        {p.total > p.shown && (
          <p className="note">
            The first {nf.format(p.shown)} of {nf.format(p.total)} sites, in name order; each opens in the explorer.{' '}
            <a href={p.explore}>All {nf.format(p.total)} are in the explorer</a>.
          </p>
        )}
      </section>
    </Chrome>
  )
}
