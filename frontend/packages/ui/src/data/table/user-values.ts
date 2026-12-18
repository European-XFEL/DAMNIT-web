import type { CellValue } from './table-data.types'

// A save sends this as `previous`, and the server compares it with what it
// stored, so the cell, a paste and a retry must all derive it alike.
export function commentText(value: CellValue): string {
  return value == null ? '' : String(value)
}
