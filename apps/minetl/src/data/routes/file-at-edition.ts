// GET /<dataset>/@<edition>/<path>: a file as a named edition published it. Immutable.
import { readFile } from '../files'
import { NotFound } from '../hub'
import { editionSha } from '../editions'
import { dataset, PATH_PARAMS } from './params'
import { defineRoute } from '../route'

export const route = defineRoute<{ dataset: string; edition: string; path: string }>({
  name: 'fileAtEdition',
  method: 'GET',
  path: '/:dataset/@:edition/*path',
  summary: 'A file of an allowed dataset as a named edition published it',
  params: [PATH_PARAMS.dataset, { name: 'edition', description: 'An edition id, as <date>.<n> (or a consumer edition such as <date>.<n>+a<k>)' }, PATH_PARAMS.path],
  response: 'file',
  cache: 'immutable',
  handler: async (p, deps, request) => {
    const ds = dataset(deps, p.dataset)
    const sha = await editionSha(deps, ds, p.edition)
    if (!sha) throw new NotFound(`no edition ${p.edition} of ${p.dataset}`)
    return readFile(deps, ds, sha, p.path, request.headers.get('range'))
  },
})
