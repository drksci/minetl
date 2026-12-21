// Escaping-by-default HTML templates: interpolated values are escaped unless wrapped by raw() or produced by html``.
export class Safe { constructor(readonly value: string) {} toString() { return this.value } }
export const raw = (s: string) => new Safe(s)

const ESC: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
export const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ESC[c] as string)

type Part = Safe | string | number | null | undefined | false | Part[]

function render(p: Part): string {
  if (p instanceof Safe) return p.value
  if (Array.isArray(p)) return p.map(render).join('')
  if (p === null || p === undefined || p === false) return ''
  return esc(String(p))
}

export function html(strings: TemplateStringsArray, ...parts: Part[]): Safe {
  return new Safe(strings.reduce((out, s, i) => out + s + (i < parts.length ? render(parts[i] as Part) : ''), ''))
}
