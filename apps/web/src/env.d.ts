// The Worker's bindings, as far as the app uses them (wrangler.jsonc: assets.binding and vars; deploy.yml: --var).
declare module 'cloudflare:workers' {
  export const env: {
    ASSETS: { fetch(input: Request | string | URL, init?: RequestInit): Promise<Response> }
    SITE_HERO?: string // "mapbox" turns the site pages' hero picture on; anything else is off (src/site/hero.ts)
    MAPBOX_PUBLIC_TOKEN?: string
  }
}
