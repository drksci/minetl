// The Worker's entry: the TanStack Start handler. Built files under /dossier/minetl/_app are static assets and never reach it.
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'

export default createServerEntry({ fetch: (request, opts) => handler.fetch(request, opts) })
