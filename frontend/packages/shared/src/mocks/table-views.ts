type JsonObject = { [key: string]: Json }
type Json = null | boolean | number | string | Json[] | JsonObject

// The All runs view of each proposal, held in memory the way the API holds it
// in its file. A reload starts a fresh one, as nobody had changed the view.
export type TableViews = {
  read(proposal: string): { layout: Json; last_change_id: number }
  change(proposal: string, change: Json): number
}

export function createTableViews(): TableViews {
  const layouts = new Map<string, Json>()
  let lastChangeId = 0

  return {
    read: (proposal) => ({
      layout: layouts.get(proposal) ?? {},
      last_change_id: lastChangeId,
    }),
    change: (proposal, change) => {
      layouts.set(
        proposal,
        mergePatch({ target: layouts.get(proposal) ?? {}, patch: change })
      )
      lastChangeId += 1

      return lastChangeId
    },
  }
}

type MergePatchOptions = { target: Json; patch: Json }

// RFC 7396, as SQLite's json_patch applies it.
function mergePatch({ target, patch }: MergePatchOptions): Json {
  if (!isObject(patch)) {
    return patch
  }

  const merged = isObject(target) ? { ...target } : {}
  for (const [key, value] of Object.entries(patch)) {
    if (value === null) {
      delete merged[key]
    } else {
      merged[key] = mergePatch({ target: merged[key] ?? null, patch: value })
    }
  }
  return merged
}

function isObject(value: Json): value is JsonObject {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}
