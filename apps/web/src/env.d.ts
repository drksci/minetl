// The Worker's bindings, as far as the app uses them (wrangler.jsonc: assets.binding, r2_buckets).
declare module 'cloudflare:workers' {
  export const env: {
    ASSETS: { fetch(input: Request | string | URL, init?: RequestInit): Promise<Response> }
    PAGES?: { get(key: string): Promise<{ text(): Promise<string> } | null> }
  }
}
