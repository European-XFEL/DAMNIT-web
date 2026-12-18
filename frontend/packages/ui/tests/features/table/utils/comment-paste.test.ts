import { expect, test } from 'vitest'

import {
  selectedCommentRows,
  unloadedRows,
} from '#src/features/table/utils/comment-paste'

const COMMENT_COLUMN = 2

test('a selection of cells outside the Comment column covers no comment', () => {
  const current = {
    cell: [COMMENT_COLUMN + 1, 3] as [number, number],
    range: { x: COMMENT_COLUMN + 1, y: 3, width: 2, height: 3 },
    rangeStack: [],
  }

  expect(selectedCommentRows(current, COMMENT_COLUMN)).toEqual([])
})

test('lines left out over two unloaded spans keep the loaded lines between them', () => {
  const loadedRows = new Set([10, 12, 13])

  expect(
    unloadedRows(
      [
        { row: 10, text: 'Dark run' },
        { row: 11, text: 'Beam lost' },
        { row: 12, text: 'Sample moved' },
        { row: 13, text: 'Beam back' },
        { row: 14, text: 'Shutter closed' },
      ],
      { isLoaded: (row) => loadedRows.has(row) }
    )
  ).toEqual({
    rows: [11, 14],
    lines: ['Beam lost', 'Sample moved', 'Beam back', 'Shutter closed'],
  })
})
