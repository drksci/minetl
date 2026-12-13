// SPIKE: a static server with brotli, used for both the spike and the baseline so the comparison is
// like for like. Extensionless paths map to .html (as Workers static assets do).
import { createServer } from 'node:http'
import { readFileSync, statSync, existsSync } from 'node:fs'
import { extname, join, resolve } from 'node:path'
import { brotliCompressSync, constants } from 'node:zlib'
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.wasm': 'application/wasm', '.parquet': 'application/octet-stream' }
const cache = new Map()
export function serve(root, port) {
  root = resolve(root)
  return new Promise((ok) => {
    const srv = createServer((req, res) => {
      let p = decodeURIComponent(new URL(req.url, 'http://x').pathname)
      let f = join(root, p)
      if (p.endsWith('/')) f = join(f, 'index.html')
      else if (!extname(p) && existsSync(f + '.html')) f += '.html'
      if (!f.startsWith(root) || !existsSync(f) || statSync(f).isDirectory()) { res.writeHead(404); return res.end('not found') }
      const type = TYPES[extname(f)] || 'application/octet-stream'
      const compressible = /text|json|javascript|svg|wasm/.test(type)
      const br = compressible && /\bbr\b/.test(req.headers['accept-encoding'] || '')
      let body = cache.get(f + br)
      if (!body) { body = readFileSync(f); if (br) body = brotliCompressSync(body, { params: { [constants.BROTLI_PARAM_QUALITY]: 5 } }); cache.set(f + br, body) }
      res.writeHead(200, { 'content-type': type, 'content-length': body.length, 'cache-control': 'no-store', ...(br ? { 'content-encoding': 'br' } : {}) })
      res.end(body)
    })
    srv.listen(port, () => ok(srv))
  })
}
