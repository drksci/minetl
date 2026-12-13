import type { ReactNode } from 'react'
import { path, type Crumb } from '../lib/pages'

// The frame every page shares: safety notice, header, main, footer. Colour and size come from
// the drksci tokens (site/tokens.css) through styles/app.css.
export function Chrome({ children }: { children: ReactNode }) {
  return (
    <>
      <div className="notice" role="note">
        <b>Safety</b>
        <span>Old mine workings are dangerous and recorded positions can be wrong. Not for navigation or safety decisions.</span>
      </div>
      <header className="top">
        <a className="brand" href={path()} aria-label="Abandoned Mines Atlas, home">
          <span className="brand-mark" aria-hidden="true">AMA</span>
          <span className="brand-name">Abandoned Mines Atlas</span>
        </a>
        <nav aria-label="Main">
          <a href={path('explore')}>Explorer</a>
          <a href={`${path('explore')}#/sources`}>Sources</a>
          <a href={`${path('explore')}#/data`}>Data</a>
          <a href={`${path('explore')}#/about`}>About</a>
        </nav>
      </header>
      <main>{children}</main>
      <footer>
        <p>
          Mine sites and mineral occurrences harmonised from open government datasets, each CC BY 4.0; attribution for every source is on the{' '}
          <a href={`${path('explore')}#/sources`}>licences and sources</a> page. Not for navigation or safety decisions: old workings are dangerous and positions can be wrong.{' '}
          <a href="https://drksci.com">drksci.com</a>
        </p>
      </footer>
    </>
  )
}

export function Breadcrumbs({ crumbs }: { crumbs: Crumb[] }) {
  return (
    <nav className="crumbs" aria-label="Breadcrumb">
      <ol>
        {crumbs.map((c, i) => (
          <li key={i} {...(c.path ? {} : { 'aria-current': 'page' as const })}>
            {c.path ? <a href={c.path}>{c.name}</a> : c.name}
          </li>
        ))}
      </ol>
    </nav>
  )
}
