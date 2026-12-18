import { expect, test } from 'vitest'

import { selectedCommentRows } from '#src/features/table/utils/comment-paste'

const COMMENT_COLUMN = 2

test('a selection of cells outside the Comment column covers no comment', () => {
  const current = {
    cell: [COMMENT_COLUMN + 1, 3] as [number, number],
    range: { x: COMMENT_COLUMN + 1, y: 3, width: 2, height: 3 },
    rangeStack: [],
  }

  expect(selectedCommentRows(current, COMMENT_COLUMN)).toEqual([])
})
