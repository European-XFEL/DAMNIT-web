import type { GridSelection } from '@glideapps/glide-data-grid'

export type CommentRowEdit = { row: number; text: string }

export type UnloadedRows = { rows: number[]; lines: string[] }

type UnloadedRowsOptions = { isLoaded: (row: number) => boolean }

// The rows whose Comment cell a cell selection covers. A column selection
// covers none.
export function selectedCommentRows(
  current: GridSelection['current'],
  commentColumn: number
): number[] {
  const rects = current ? [current.range, ...current.rangeStack] : []
  const rows = new Set<number>()
  for (const { x, y, width, height } of rects) {
    if (commentColumn < x || commentColumn >= x + width) {
      continue
    }

    for (let row = y; row < y + height; row++) {
      rows.add(row)
    }
  }

  return [...rows].sort((a, b) => a - b)
}

// The rows a paste left out since their run had not loaded, and its lines from
// the first of them to the last. A loaded row between keeps its line, so the
// lines pasted again on the first row land each on its own run.
export function unloadedRows(
  rowEdits: CommentRowEdit[],
  { isLoaded }: UnloadedRowsOptions
): UnloadedRows {
  const unloaded = rowEdits.filter(({ row }) => !isLoaded(row))
  if (unloaded.length === 0) {
    return { rows: [], lines: [] }
  }

  const first = rowEdits.indexOf(unloaded[0])
  const last = rowEdits.indexOf(unloaded[unloaded.length - 1])

  return {
    rows: unloaded.map(({ row }) => row),
    lines: rowEdits.slice(first, last + 1).map(({ text }) => text),
  }
}
