// The explorer as a route of the app (docs/SPEC-APP.md section 3, slice 3). Same explorer: its markup is
// site/index.html, read by `python -m ama.pages` into data/pages/explorer.json and rendered here; its
// scripts are the unchanged site/ modules, copied to <assets>/explore/ and started once React has
// hydrated (the explorer writes into this markup, so it must not run before React has adopted it).
// The shell is prerendered to dossier-ama-explore.html; the landing page reaches it by client
// navigation. The explorer keeps its state in the URL hash (#/?a1=…), which it writes itself.
import { createElement, useEffect, useLayoutEffect, type ReactElement } from 'react'
import { createFileRoute } from '@tanstack/react-router'
import shellJson from '../../public/dossier-ama-assets/data/pages/explorer.json'
import summary from '../../public/dossier-ama-assets/data/pages/summary.json'
import exploreCss from '../../../../site/app.css?url'
// the landing page's stylesheet, taken out when the explorer is reached by client navigation
import landingCss from '../styles/app.css?url'
import { attrsToProps, dropStylesheets, leaveExplorer, startExplorer, QUERY_TO_HASH, type ExplorerShell } from '../explore'

const shell = shellJson as unknown as ExplorerShell

const MODULE = `/${summary.base}-assets/explore/app.js`

export const Route = createFileRoute('/dossier-ama-explore')({
  staticData: { body: attrsToProps(shell.body) },
  head: () => ({
    meta: [{ title: shell.title }, { name: 'description', content: shell.description }],
    links: [
      { rel: 'stylesheet', href: exploreCss },
      // fetched while React loads, run once it has hydrated
      { rel: 'modulepreload', href: MODULE },
    ],
    // a plain ?query (old links, the index pages' "Open in the explorer") becomes the #/?query state
    // before the router reads the address
    scripts: [{ children: QUERY_TO_HASH }],
  }),
  // the explorer never releases its map, worker and listeners: leaving it loads the next page in full
  onLeave: leaveExplorer,
  component: Explorer,
})

// The top-level elements of site/index.html's body, each with its inner HTML as written. React owns
// only these elements; what the explorer later writes inside them is never touched by a re-render,
// because their props do not change.
const elements: ReactElement[] = shell.elements.map((e, i) =>
  createElement(e.tag, { key: i, ...attrsToProps(e.attrs), dangerouslySetInnerHTML: { __html: e.html } }),
)

function Explorer() {
  // before the first paint, so the explorer is never drawn with the landing page's rules
  useLayoutEffect(() => void dropStylesheets([landingCss]), [])
  useEffect(() => startExplorer(MODULE), [])
  return <>{elements}</>
}
