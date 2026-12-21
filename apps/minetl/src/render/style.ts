import { TOKENS_CSS } from '../generated/tokens'

const PAGE_CSS = `
*{box-sizing:border-box}
html{color-scheme:light dark}
body{margin:0;background:var(--ds-color-paper);color:var(--ds-color-ink);font:var(--ds-step-0)/var(--ds-leading-body) var(--ds-font-sans)}
a{color:inherit;text-decoration-thickness:var(--ds-line-hair);text-underline-offset:.2em}
a:focus-visible{outline:var(--ds-line-bold) solid var(--ds-pen-blue);outline-offset:3px}
.skip{position:absolute;left:-999px;top:0;background:var(--ds-color-ink);color:var(--ds-color-paper);padding:var(--ds-space-2) var(--ds-space-3);z-index:3}
.skip:focus{left:var(--ds-space-2)}
.frame{max-width:var(--ds-measure-frame);margin:0 auto;padding:0 var(--ds-space-4)}
.mono{font-family:var(--ds-font-mono)}
.banner{background:var(--ds-color-sunken);border-bottom:var(--ds-line-hair) solid var(--ds-color-hair);font-size:var(--ds-step--1);padding:var(--ds-space-2) 0}
.banner strong{font-weight:600}
.banner-stale{border-bottom:var(--ds-line-bold) solid var(--ds-pen-amber)}
.crumbs{font-size:var(--ds-step--1);color:var(--ds-color-mute);padding:var(--ds-space-4) 0 0}
.hero{padding:var(--ds-space-5) 0 var(--ds-space-4)}
.hero h1{font-size:var(--ds-step-4);line-height:var(--ds-leading-tight);letter-spacing:var(--ds-tracking-display);margin:0 0 var(--ds-space-3);font-weight:650}
.hero h1 .dot{color:var(--ds-pen-pink)}
.hero p.lede{max-width:var(--ds-measure-body);margin:0 0 var(--ds-space-4);font-size:var(--ds-step-1);line-height:1.3;letter-spacing:var(--ds-tracking-tight)}
.badges{display:flex;flex-wrap:wrap;gap:var(--ds-space-2);margin:0;padding:0;list-style:none}
.badge{display:inline-flex;border:var(--ds-line-hair) solid var(--ds-color-hair);border-radius:999px;font-size:var(--ds-step--1);overflow:hidden;background:var(--ds-color-raised)}
.badge dt,.badge dd{margin:0;padding:var(--ds-space-1) var(--ds-space-3)}
.badge dt{background:var(--ds-color-sunken);color:var(--ds-color-mute);letter-spacing:var(--ds-tracking-wide);text-transform:uppercase;font-size:.72rem;display:flex;align-items:center}
.badge dd{font-family:var(--ds-font-mono)}
section{padding:var(--ds-space-5) 0 0}
h2{font-size:var(--ds-step-2);letter-spacing:var(--ds-tracking-tight);margin:0 0 var(--ds-space-3);line-height:1.1}
h2 small{font-size:var(--ds-step--1);color:var(--ds-color-mute);font-weight:400;letter-spacing:0;margin-left:var(--ds-space-2)}
.scroll{border:var(--ds-line-hair) solid var(--ds-color-hair);border-radius:8px;background:var(--ds-color-raised);padding:var(--ds-space-2)}
figure.lineage-fig{margin:0}
svg.lineage{display:block;max-width:100%;height:auto;margin:0 auto}
svg.lineage-v{display:none;width:min(100%,22rem)}
@media (max-width:640px){svg.lineage-h{display:none}svg.lineage-v{display:block}}
.node rect{fill:var(--ds-color-sunken);stroke:var(--ds-color-ink);stroke-width:1.5}
.node.n-planned rect,.node.n-source rect{stroke:var(--ds-color-mute);stroke-dasharray:5 4}
.node.n-source rect{stroke-dasharray:none}
.node.n-live rect{stroke:var(--ds-pen-teal);stroke-width:2.5}
.node.n-in_progress rect{stroke:var(--ds-pen-amber);stroke-width:2.5}
.node.n-failed rect{stroke:var(--ds-pen-pink);stroke-width:2.5}
.node text{fill:var(--ds-color-ink);font-family:var(--ds-font-sans)}
.t-title{font-size:17px;font-weight:650}.t-sub{font-size:12px;fill:var(--ds-color-mute)!important}.t-meta{font-size:12px;font-family:var(--ds-font-mono)!important}
.edge{stroke:var(--ds-color-mute);stroke-width:1.5;fill:none}.edge-head{stroke:var(--ds-color-mute);stroke-width:1.5;fill:none}
.legend{font-size:var(--ds-step--1);color:var(--ds-color-mute);margin:var(--ds-space-2) 0 0}
.grid{display:grid;gap:var(--ds-space-3);grid-template-columns:repeat(auto-fill,minmax(var(--ds-measure-tile),1fr));list-style:none;margin:0;padding:0}
.card{position:relative;background:var(--ds-color-raised);border:var(--ds-line-hair) solid var(--ds-color-hair);border-radius:8px;padding:var(--ds-space-3) var(--ds-space-3) var(--ds-space-3) var(--ds-space-4);height:100%;display:flex;flex-direction:column;gap:var(--ds-space-2)}
.card::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;border-radius:8px 0 0 8px;background:var(--ds-color-hair)}
.card.s-live::before{background:var(--ds-pen-teal)}.card.s-in_progress::before{background:var(--ds-pen-amber)}.card.s-failed::before{background:var(--ds-pen-pink)}
.card:hover{border-color:var(--ds-color-mute)}
.card h3{margin:0;font-size:var(--ds-step-0);line-height:1.25;font-weight:600}
.card h3 a{text-decoration:none}.card h3 a::after{content:"";position:absolute;inset:0}
.card .meta{font-size:var(--ds-step--1);color:var(--ds-color-mute);margin:0}
.card .foot{margin-top:auto;display:flex;justify-content:space-between;align-items:center;gap:var(--ds-space-2);font-size:var(--ds-step--1)}
.chip{display:inline-flex;align-items:center;gap:.4em;border:var(--ds-line-hair) solid var(--ds-color-hair);border-radius:999px;padding:.1em .7em;font-size:var(--ds-step--1);background:var(--ds-color-paper);white-space:nowrap}
.chip .glyph{font-size:.9em}
.chip-live .glyph{color:var(--ds-pen-teal)}.chip-in_progress .glyph{color:var(--ds-pen-amber)}.chip-failed .glyph{color:var(--ds-pen-pink)}.chip-planned .glyph{color:var(--ds-color-mute)}
.lic{font-family:var(--ds-font-mono);font-size:.78rem;color:var(--ds-color-mute)}
.steps{display:grid;gap:var(--ds-space-3);grid-template-columns:repeat(auto-fit,minmax(14rem,1fr));margin:0;padding:0;list-style:none;counter-reset:s}
.steps li{counter-increment:s;border-top:var(--ds-line-bold) solid var(--ds-color-ink);padding-top:var(--ds-space-2)}
.steps li::before{content:counter(s,decimal-leading-zero);font-family:var(--ds-font-mono);font-size:var(--ds-step--1);color:var(--ds-color-mute);display:block}
.steps strong{display:block;font-size:var(--ds-step-0)}
.steps span{color:var(--ds-color-mute);font-size:var(--ds-step--1)}
.links{display:flex;flex-wrap:wrap;gap:var(--ds-space-3);margin:var(--ds-space-3) 0 0;padding:0;list-style:none;font-size:var(--ds-step--1)}
dl.facts{display:grid;grid-template-columns:max-content 1fr;gap:var(--ds-space-2) var(--ds-space-4);margin:0;max-width:var(--ds-measure-body)}
dl.facts dt{color:var(--ds-color-mute);font-size:var(--ds-step--1);padding-top:.15em}dl.facts dd{margin:0;overflow-wrap:anywhere}
.note{max-width:var(--ds-measure-body);border-left:var(--ds-line-bold) solid var(--ds-color-hair);padding-left:var(--ds-space-3);color:var(--ds-color-mute)}
footer{margin-top:var(--ds-space-6);border-top:var(--ds-line-hair) solid var(--ds-color-hair);padding:var(--ds-space-4) 0 var(--ds-space-5);font-size:var(--ds-step--1);color:var(--ds-color-mute)}
footer .mono{font-size:.78rem}
`

export const CSS = TOKENS_CSS + PAGE_CSS

/** 32-bit FNV-1a, enough to version the stylesheet URL. */
function fnv(s: string): string {
  let h = 0x811c9dc5
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193) }
  return (h >>> 0).toString(16).padStart(8, '0')
}
export const CSS_VERSION = fnv(CSS)
