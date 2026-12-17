import { expect, test } from 'vitest'

import {
  BUILT_IN_LAYOUT,
  layoutPatch,
  patchLayout,
} from '#src/features/table/utils/table-layout'

const SAVED = {
  ...BUILT_IN_LAYOUT,
  columnOrder: ['energy', 'run'],
  columnSizing: { run: 80, energy: 120 },
}

test('a patch sets and removes single columns and leaves the rest', () => {
  const patched = patchLayout(SAVED, {
    columnSizing: { run: null, delay: 90 },
  })

  expect(patched).toEqual({
    ...SAVED,
    columnSizing: { energy: 120, delay: 90 },
  })
})

test('a null puts a whole part back to the built-in layout', () => {
  const patched = patchLayout(SAVED, { columnOrder: null, columnSizing: null })

  expect(patched).toEqual(BUILT_IN_LAYOUT)
})

test('a change to one column sends only that column', () => {
  const after = { ...SAVED, columnSizing: { run: 80, energy: 150 } }

  expect(layoutPatch(SAVED, after)).toEqual({ columnSizing: { energy: 150 } })
})

test('a reset sends one null for the part it emptied', () => {
  const after = { ...SAVED, columnOrder: [], columnSizing: {} }

  expect(layoutPatch(SAVED, after)).toEqual({
    columnOrder: null,
    columnSizing: null,
  })
})

test('unchecking the last tag removes only that tag', () => {
  const before = { ...SAVED, checkedTags: { detector: true as const } }

  expect(layoutPatch(before, SAVED)).toEqual({
    checkedTags: { detector: null },
  })
})

test('an action that changed nothing sends no patch', () => {
  expect(layoutPatch(SAVED, { ...SAVED })).toBeNull()
})
