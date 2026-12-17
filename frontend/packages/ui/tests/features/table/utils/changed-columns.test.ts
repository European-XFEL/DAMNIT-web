import { expect, test } from 'vitest'

import type { Variable } from '#src/data/table/table-data.types'
import {
  movedColumns,
  visiblyChangedColumns,
} from '#src/features/table/utils/changed-columns'
import { BUILT_IN_LAYOUT } from '#src/features/table/utils/table-layout'

const variables: Variable[] = ['run', 'energy', 'delay', 'sample', 'mean'].map(
  (name) => ({ name, tags: [] })
)

test('a drag moves only the dropped column, not the ones it passed', () => {
  expect(
    movedColumns(
      ['run', 'energy', 'delay', 'sample', 'mean'],
      ['run', 'delay', 'sample', 'mean', 'energy']
    )
  ).toEqual(['energy'])
})

test('moving a column from the server order flashes that column', () => {
  const flash = visiblyChangedColumns({
    variables,
    before: BUILT_IN_LAYOUT,
    change: { columnOrder: ['mean', 'run', 'energy', 'delay', 'sample'] },
  })

  expect(flash).toEqual({ columns: ['mean'], groups: [] })
})

test('resizing flashes the resized columns', () => {
  const flash = visiblyChangedColumns({
    variables,
    before: { ...BUILT_IN_LAYOUT, columnSizing: { delay: 70 } },
    change: { columnSizing: { energy: 140, delay: null } },
  })

  expect(flash.columns).toEqual(['energy', 'delay'])
})

test('resetting the widths flashes the columns that had one', () => {
  const flash = visiblyChangedColumns({
    variables,
    before: { ...BUILT_IN_LAYOUT, columnSizing: { delay: 70, mean: 90 } },
    change: { columnSizing: null },
  })

  expect(flash.columns).toEqual(['delay', 'mean'])
})

test('showing columns flashes only those that were hidden', () => {
  const flash = visiblyChangedColumns({
    variables,
    before: {
      ...BUILT_IN_LAYOUT,
      columnVisibility: { energy: false, delay: true },
    },
    change: { columnVisibility: { energy: true, delay: true, sample: true } },
  })

  expect(flash.columns).toEqual(['energy'])
})

test('resetting the visibility flashes the columns it shows again', () => {
  const flash = visiblyChangedColumns({
    variables,
    before: {
      ...BUILT_IN_LAYOUT,
      columnVisibility: { energy: false, delay: true },
    },
    change: { columnVisibility: null },
  })

  expect(flash.columns).toEqual(['energy'])
})

test('hiding a column or picking a tag flashes nothing', () => {
  const flash = visiblyChangedColumns({
    variables,
    before: BUILT_IN_LAYOUT,
    change: {
      columnVisibility: { energy: false },
      checkedTags: { detector: true },
    },
  })

  expect(flash.columns).toEqual([])
})
