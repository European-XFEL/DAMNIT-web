import { VARIABLES } from '#src/constants'
import { applyColumnOrder } from '#src/data/table/column-order'
import type { Variable } from '#src/data/table/table-data.types'
import type { ChangedColumns } from '#src/features/table/types/table.types'
import {
  patchLayout,
  type LayoutPatch,
  type TableLayout,
} from '#src/features/table/utils/table-layout'

type VisiblyChangedColumnsParams = {
  variables: Variable[]
  before: TableLayout
  change: LayoutPatch
}

// What another tab's change visibly did to this tab's table: resized, newly
// shown and moved columns. A hide or a tag pick leaves nothing to point at.
export function visiblyChangedColumns({
  variables,
  before,
  change,
}: VisiblyChangedColumnsParams): ChangedColumns {
  const after = patchLayout(before, change)
  const columns = new Set<string>()

  if (change.columnOrder !== undefined) {
    const drawn = (layout: TableLayout) =>
      applyColumnOrder(variables, layout.columnOrder).map(({ name }) => name)
    for (const name of movedColumns(drawn(before), drawn(after))) {
      columns.add(name)
    }
  }

  if (change.columnSizing !== undefined) {
    for (const name of Object.keys(
      change.columnSizing ?? before.columnSizing
    )) {
      columns.add(name)
    }
  }

  if (change.columnVisibility !== undefined) {
    for (const name of Object.keys(
      change.columnVisibility ?? before.columnVisibility
    )) {
      if (!isShown(before, name) && isShown(after, name)) {
        columns.add(name)
      }
    }
  }

  return { columns: [...columns], groups: [] }
}

// Proposal starts hidden, as use-column-visibility.ts has it while every run is
// the opened proposal's own.
function isShown(layout: TableLayout, name: string) {
  return layout.columnVisibility[name] ?? name !== VARIABLES.proposal
}

// The columns outside the longest subsequence that kept its order, so a drag
// flashes the column dropped and not every column it passed.
export function movedColumns(before: string[], after: string[]): string[] {
  const position = new Map(before.map((name, index) => [name, index]))
  const kept = after.filter((name) => position.has(name))
  const inOrder = longestIncreasingSubsequence(
    kept.map((name) => position.get(name)!)
  )

  return kept.filter((_, index) => !inOrder.has(index))
}

// The indices of one longest strictly increasing subsequence, by patience
// sorting: `tails[k]` ends the best subsequence of length k + 1 found so far.
function longestIncreasingSubsequence(values: number[]): Set<number> {
  const tails: number[] = []
  const previous: number[] = []

  values.forEach((value, index) => {
    let low = 0
    let high = tails.length
    while (low < high) {
      const middle = (low + high) >> 1
      if (values[tails[middle]] < value) {
        low = middle + 1
      } else {
        high = middle
      }
    }
    previous[index] = low > 0 ? tails[low - 1] : -1
    tails[low] = index
  })

  const subsequence = new Set<number>()
  for (let index = tails.at(-1) ?? -1; index !== -1; index = previous[index]) {
    subsequence.add(index)
  }
  return subsequence
}
