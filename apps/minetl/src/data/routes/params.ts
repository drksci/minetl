// Parameters shared by the file routes (not a route: it exports no `route`).
import type { DataDeps, Dataset } from '../deps'
import { NotFound } from '../hub'

export const PATH_PARAMS = {
  dataset: { name: 'dataset', description: 'An allowed dataset: the id of its dataset URN (registry, sources) or an allowed consumer dataset' },
  path: { name: 'path', description: 'A path inside the dataset repository, such as editions/current.json or cards/<urn>.json' },
}

export function dataset(deps: DataDeps, name: string): Dataset {
  const ds = deps.datasets.get(name)
  if (!ds) throw new NotFound(`unknown dataset ${name}`)
  return ds
}
