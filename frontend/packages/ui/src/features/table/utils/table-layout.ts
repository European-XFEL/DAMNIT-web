import { isEmpty, isEqual, union } from 'lodash-es'

// The part of the table's state that a saved view keeps, keyed as the API
// stores it.
export type TableLayout = {
  columnVisibility: Record<string, boolean>
  columnOrder: string[]
  columnSizing: Record<string, number>
  checkedTags: Record<string, true>
}

// A JSON merge patch of a layout, as the API applies it: a null puts that part
// or that column back to the built-in layout.
export type LayoutPatch = {
  columnVisibility?: Record<string, boolean | null> | null
  columnOrder?: string[] | null
  columnSizing?: Record<string, number | null> | null
  checkedTags?: Record<string, true | null> | null
}

export const BUILT_IN_LAYOUT: TableLayout = {
  columnVisibility: {},
  columnOrder: [],
  columnSizing: {},
  checkedTags: {},
}

// The layout's part of a wider state, such as the table slice's, which keeps
// its checked tags as a list.
export function layoutOf(
  state: Omit<TableLayout, 'checkedTags'> & { checkedTags: string[] }
): TableLayout {
  return {
    columnVisibility: state.columnVisibility,
    columnOrder: state.columnOrder,
    columnSizing: state.columnSizing,
    checkedTags: Object.fromEntries(
      state.checkedTags.map((tag) => [tag, true as const])
    ),
  }
}

export function checkedTagsOf(layout: TableLayout) {
  return Object.keys(layout.checkedTags)
}

export function patchLayout(
  layout: TableLayout,
  patch: LayoutPatch
): TableLayout {
  return {
    columnVisibility: patchMap(layout.columnVisibility, patch.columnVisibility),
    columnOrder:
      patch.columnOrder === undefined
        ? layout.columnOrder
        : (patch.columnOrder ?? []),
    columnSizing: patchMap(layout.columnSizing, patch.columnSizing),
    checkedTags: patchMap(layout.checkedTags, patch.checkedTags),
  }
}

function patchMap<Value>(
  map: Record<string, Value>,
  patch: Record<string, Value | null> | null | undefined
): Record<string, Value> {
  if (patch === undefined) {
    return map
  }
  if (patch === null) {
    return {}
  }

  const patched = { ...map }
  for (const [key, value] of Object.entries(patch)) {
    if (value === null) {
      delete patched[key]
    } else {
      patched[key] = value
    }
  }
  return patched
}

// The patch that turns `before` into `after`, or null when they hold the same.
export function layoutPatch(
  before: TableLayout,
  after: TableLayout
): LayoutPatch | null {
  const patch: LayoutPatch = {}

  const visibility = mapPatch(before.columnVisibility, after.columnVisibility)
  if (visibility !== undefined) {
    patch.columnVisibility = visibility
  }
  if (!isEqual(before.columnOrder, after.columnOrder)) {
    patch.columnOrder = after.columnOrder.length ? after.columnOrder : null
  }
  const sizing = mapPatch(before.columnSizing, after.columnSizing)
  if (sizing !== undefined) {
    patch.columnSizing = sizing
  }
  // Tag by tag even when none is left, so a tag another tab checked meanwhile
  // stays checked.
  if (!isEqual(before.checkedTags, after.checkedTags)) {
    patch.checkedTags = keyPatch(before.checkedTags, after.checkedTags)
  }

  return isEmpty(patch) ? null : patch
}

// An emptied map is a reset, sent as one null rather than a null per key.
function mapPatch<Value>(
  before: Record<string, Value>,
  after: Record<string, Value>
): Record<string, Value | null> | null | undefined {
  if (isEqual(before, after)) {
    return undefined
  }
  if (isEmpty(after)) {
    return null
  }

  return keyPatch(before, after)
}

function keyPatch<Value>(
  before: Record<string, Value>,
  after: Record<string, Value>
): Record<string, Value | null> {
  const patch: Record<string, Value | null> = {}
  for (const key of union(Object.keys(before), Object.keys(after))) {
    if (before[key] !== after[key]) {
      patch[key] = Object.hasOwn(after, key) ? after[key] : null
    }
  }
  return patch
}
