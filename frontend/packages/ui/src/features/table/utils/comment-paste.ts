import type { GridSelection } from '@glideapps/glide-data-grid'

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
