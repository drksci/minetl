// GET /<dataset>/current/<path>: the file at the current edition, served directly (a redirect would cost a request).
import { readFile } from '../files'
import { NotFound } from '../hub'
import { pointer } from '../pointer'
import { dataset, PATH_PARAMS } from './params'
import { CACHE_CONTROL, defineRoute } from '../route'

export const route = defineRoute<{ dataset: string; path: string }>({
  name: 'fileCurrent',
  method: 'GET',
  path: '/:dataset/current/*path',
  summary: 'A file of an allowed dataset at its current edition',
  params: [PATH_PARAMS.dataset, PATH_PARAMS.path],
  response: 'file',
  cache: 'current',
  handler: async (p, deps, request) => {
    const ds = dataset(deps, p.dataset)
    const ptr = await pointer(deps, ds.name)
    if (!ptr) throw new NotFound(`${ds.name} has no edition yet`)
    const res = await readFile(deps, ds, ptr.sha, p.path, request.headers.get('range'))
    const headers = new Headers(res.headers)
    headers.set('cache-control', CACHE_CONTROL.current)
    headers.set('x-minetl-edition', ptr.edition)
    headers.set('x-minetl-sha', ptr.sha)
    return new Response(res.body, { status: res.status, headers })
  },
})
