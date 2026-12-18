import { DTYPES, VARIABLES } from '#src/constants'
import type { Cell } from '#src/data/table/table-data.types'
import type { CellTooltip } from '#src/features/table/components/tooltips/table-tooltip'
import {
  asOneLine,
  drawsAsText,
  toSparkline,
} from '#src/features/table/utils/cells'
import { fitText } from '#src/features/table/utils/fit-text'
import { hoveredIndexAt, type HoveredIndexAtParams } from '#src/utils/sparkline'

// `contentWidth` is the width the grid draws a text in, as `textWidth` gives.
type CellTooltipParams = HoveredIndexAtParams & {
  // The width the grid draws a text at, in px.
  measureText: (text: string) => number
}

export const cellTooltip = (
  cell: Cell,
  { measureText, ...pointer }: CellTooltipParams
): CellTooltip | undefined => {
  const { value, dtype } = cell.summary

  if (cell.error) {
    return { kind: 'error', error: cell.error }
  }
  if (dtype === DTYPES.image && typeof value === 'string' && value) {
    return { kind: 'image', src: value }
  }
  // A comment draws its breaks as spaces.
  if (drawsAsText(dtype) && value != null && value !== '') {
    const text =
      cell.name === VARIABLES.comment ? asOneLine(String(value)) : String(value)
    const drawn = fitText(text, {
      width: pointer.contentWidth,
      measure: measureText,
    })
    return drawn === text ? undefined : { kind: 'text', text }
  }
  if (dtype !== DTYPES.array1d) {
    return undefined
  }

  const sparkline = toSparkline(value)
  if (!sparkline?.y.length) {
    return undefined
  }

  // The same point the cell's ring is drawn on.
  const index = hoveredIndexAt(sparkline, pointer)
  return { kind: 'sparkline', x: sparkline.x[index], y: sparkline.y[index] }
}

export function textMeasurer(font: string) {
  const context = document.createElement('canvas').getContext('2d')
  if (!context) {
    throw new Error('the browser gave no 2d canvas context')
  }

  context.font = font

  return (text: string) => context.measureText(text).width
}
