// GET /<dataset>/sha/<sha>/<path>: a file at a commit. Immutable.
import { readFile } from '../files'
import { NotFound, SHA } from '../hub'
import { dataset, PATH_PARAMS } from './params'
import { defineRoute } from '../route'

export const route = defineRoute<{ dataset: string; sha: string; path: string }>({
  name: 'fileAtSha',
  method: 'GET',
  path: '/:dataset/sha/:sha/*path',
  summary: 'A file of an allowed dataset at a commit',
  params: [PATH_PARAMS.dataset, { name: 'sha', description: 'A commit of the dataset repository (40 hex characters)' }, PATH_PARAMS.path],
  response: 'file',
  cache: 'immutable',
  handler: async (p, deps, request) => {
    if (!SHA.test(p.sha)) throw new NotFound('bad sha')
    return readFile(deps, dataset(deps, p.dataset), p.sha, p.path, request.headers.get('range'))
  },
})
