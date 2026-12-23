import { describe, expect, test } from 'vitest'

import reducer, {
  cellActivated,
  clearCheckedTags,
  columnMoved,
  columnOrderReset,
  columnResized,
  columnsFitted,
  columnWidthsReset,
  runSelected,
  selectionCleared,
  setColumnVisibility,
  setTagChecked,
  variableOpened,
  viewChanged,
  viewLoaded,
  viewRestored,
} from '#src/features/table/stores/table.slice'

describe('runSelected', () => {
  test('selects the run by its identity and shows every variable', () => {
    const state = reducer(
      undefined,
      runSelected({ proposal: '900485', run: 5 })
    )
    expect(state.rowSelection).toEqual({ '900485:5': true })
    expect(state.view.openVariable).toBeNull()
  })

  // The proposal disambiguates a run number that collides across proposals, so
  // the same number under a different proposal is a distinct selection.
  test('replaces a selected run of the same number from another proposal', () => {
    // Select the active proposal's run 5.
    let state = reducer(undefined, runSelected({ proposal: '900485', run: 5 }))
    expect(state.rowSelection).toEqual({ '900485:5': true })

    // Select a guest proposal's run of the same number.
    state = reducer(state, runSelected({ proposal: '888888', run: 5 }))
    expect(state.rowSelection).toEqual({ '888888:5': true })
  })

  // Clicking a row after drilling into a cell widens the aside back out. It used
  // to fall out of an absent payload key, so it is asserted rather than assumed.
  test('clears the variable a cell was drilled into', () => {
    let state = reducer(
      undefined,
      cellActivated({ proposal: '900485', run: 5, variable: 'motor' })
    )
    state = reducer(state, runSelected({ proposal: '900485', run: 5 }))
    expect(state.view.openVariable).toBeNull()
  })

  // Referential stability is the contract: glide is handed a selection rebuilt
  // from this map, so a redundant dispatch must not churn it.
  test('keeps the same row selection reference on a redundant dispatch', () => {
    const first = reducer(
      undefined,
      runSelected({ proposal: '900485', run: 5 })
    )
    const second = reducer(first, runSelected({ proposal: '900485', run: 5 }))
    expect(second.rowSelection).toBe(first.rowSelection)
  })
})

describe('cellActivated', () => {
  test('selects the run its cell belongs to and drills into the variable', () => {
    const state = reducer(
      undefined,
      cellActivated({ proposal: '900485', run: 5, variable: 'motor' })
    )
    expect(state.rowSelection).toEqual({ '900485:5': true })
    expect(state.view.openVariable).toBe('motor')
  })
})

describe('variableOpened', () => {
  test('replaces the open run and the cell drilled into', () => {
    let state = reducer(
      undefined,
      cellActivated({ proposal: '900485', run: 5, variable: 'motor' })
    )
    state = reducer(state, variableOpened('xgm_intensity'))
    expect(state.view.openVariable).toBe('xgm_intensity')
    expect(state.rowSelection).toEqual({})
  })
})

describe('selectionCleared', () => {
  test('closes the cell the aside shows', () => {
    let state = reducer(
      undefined,
      cellActivated({ proposal: '900485', run: 5, variable: 'motor' })
    )
    state = reducer(state, selectionCleared())
    expect(state.rowSelection).toEqual({})
    expect(state.view.openVariable).toBeNull()
  })
})

describe('setColumnVisibility', () => {
  test('sets one column without clobbering its siblings', () => {
    let state = reducer(undefined, setColumnVisibility({ a: true, b: true }))
    state = reducer(state, setColumnVisibility({ a: false }))
    expect(state.columnVisibility.a).toBe(false)
    expect(state.columnVisibility.b).toBe(true)
  })
})

describe('columnPinning', () => {
  // Nothing pins or unpins, so the seed is the whole feature: the grid reads it
  // to decide which leading columns to freeze.
  test('seeds the identity columns pinned to the start, proposal first', () => {
    const state = reducer(undefined, { type: 'unknown' })
    expect(state.columnPinning).toEqual({ start: ['proposal', 'run'], end: [] })
  })
})

describe('columnMoved', () => {
  test('writes the order and stamps the columns the drop moved', () => {
    const state = reducer(
      undefined,
      columnMoved({
        order: ['b', 'a', 'c'],
        moved: { columns: ['b'], groups: [] },
      })
    )
    expect(state.columnOrder).toEqual(['b', 'a', 'c'])
    expect(state.view.lastFlash).toEqual({
      columns: ['b'],
      groups: [],
      at: expect.any(Number),
    })
  })

  test('adds each drop to what has moved since the last reset', () => {
    let state = reducer(
      undefined,
      columnMoved({
        order: ['b', 'a', 'g.x', 'g.y'],
        moved: { columns: ['b'], groups: [] },
      })
    )
    state = reducer(
      state,
      columnMoved({
        order: ['g.x', 'g.y', 'b', 'a'],
        moved: { columns: ['g.x', 'g.y'], groups: ['g'] },
      })
    )
    state = reducer(
      state,
      columnMoved({
        order: ['g.x', 'g.y', 'a', 'b'],
        moved: { columns: ['b'], groups: [] },
      })
    )

    expect(state.view.movedSinceReset).toEqual({
      columns: ['b', 'g.x', 'g.y'],
      groups: ['g'],
    })
  })
})

describe('columnOrderReset', () => {
  test('stamps everything moved since the last reset and starts the list over', () => {
    let state = reducer(
      undefined,
      columnMoved({
        order: ['b', 'a', 'g.x', 'g.y'],
        moved: { columns: ['b'], groups: [] },
      })
    )
    state = reducer(
      state,
      columnMoved({
        order: ['g.x', 'g.y', 'b', 'a'],
        moved: { columns: ['g.x', 'g.y'], groups: ['g'] },
      })
    )

    state = reducer(state, columnOrderReset())
    expect(state.columnOrder).toEqual([])
    expect(state.view.lastFlash).toEqual({
      columns: ['b', 'g.x', 'g.y'],
      groups: ['g'],
      at: expect.any(Number),
    })
    expect(state.view.movedSinceReset).toEqual({ columns: [], groups: [] })
  })

  test('a reset with nothing moved stamps nothing', () => {
    const state = reducer(undefined, columnOrderReset())

    expect(state.view.lastFlash).toBeNull()
  })
})

describe('columnResized', () => {
  test('resizes one column without clobbering its siblings', () => {
    let state = reducer(undefined, columnResized({ variable: 'a', width: 240 }))
    state = reducer(state, columnResized({ variable: 'b', width: 60 }))
    expect(state.columnSizing).toEqual({ a: 240, b: 60 })
  })
})

describe('columnsFitted', () => {
  test('stamps the columns and groups the fit changed', () => {
    const state = reducer(
      undefined,
      columnsFitted({ columns: ['g.x', 'g.y'], groups: ['g'] })
    )

    expect(state.view.lastFlash).toEqual({
      columns: ['g.x', 'g.y'],
      groups: ['g'],
      at: expect.any(Number),
    })
  })

  test('a fit that changed nothing leaves the last flash alone', () => {
    let state = reducer(
      undefined,
      columnMoved({
        order: ['b', 'a'],
        moved: { columns: ['b'], groups: [] },
      })
    )
    state = reducer(state, columnsFitted({ columns: [], groups: [] }))

    expect(state.view.lastFlash).toMatchObject({ columns: ['b'], groups: [] })
  })
})

describe('columnWidthsReset', () => {
  test('drops every width the user set', () => {
    let state = reducer(undefined, columnResized({ variable: 'a', width: 240 }))
    state = reducer(state, columnWidthsReset({ columns: ['a'], groups: [] }))
    expect(state.columnSizing).toEqual({})
  })

  test('stamps the columns the reset put back', () => {
    let state = reducer(undefined, columnResized({ variable: 'a', width: 240 }))
    state = reducer(state, columnWidthsReset({ columns: ['a'], groups: [] }))

    expect(state.view.lastFlash).toEqual({
      columns: ['a'],
      groups: [],
      at: expect.any(Number),
    })
  })

  test('a reset that changed nothing leaves the last flash alone', () => {
    let state = reducer(
      undefined,
      columnMoved({
        order: ['b', 'a'],
        moved: { columns: ['b'], groups: [] },
      })
    )
    state = reducer(state, columnWidthsReset({ columns: [], groups: [] }))

    expect(state.view.lastFlash).toMatchObject({ columns: ['b'], groups: [] })
  })
})

describe('setTagChecked', () => {
  test('a check adds its tag and an uncheck drops it', () => {
    let state = reducer(undefined, setTagChecked({ tag: 'hot', checked: true }))
    state = reducer(state, setTagChecked({ tag: 'cold', checked: true }))
    state = reducer(state, setTagChecked({ tag: 'cold', checked: false }))
    expect(state.checkedTags).toEqual(['hot'])
  })

  test('keeps the list when a tag is already where it goes', () => {
    const state = reducer(
      undefined,
      setTagChecked({ tag: 'hot', checked: true })
    )
    const before = state.checkedTags

    // Check a tag that is already checked
    expect(
      reducer(state, setTagChecked({ tag: 'hot', checked: true })).checkedTags
    ).toBe(before)

    // Uncheck a tag that is not checked
    expect(
      reducer(state, setTagChecked({ tag: 'cold', checked: false })).checkedTags
    ).toBe(before)
  })
})

describe('clearCheckedTags', () => {
  test('unchecks every tag', () => {
    let state = reducer(undefined, setTagChecked({ tag: 'hot', checked: true }))
    state = reducer(state, clearCheckedTags())
    expect(state.checkedTags).toEqual([])
  })

  test('keeps the list when no tag is checked', () => {
    const state = reducer(undefined, clearCheckedTags())
    expect(reducer(state, clearCheckedTags()).checkedTags).toBe(
      state.checkedTags
    )
  })
})

describe('viewLoaded', () => {
  test('fills the layout from the saved view, with unsaved changes on top', () => {
    const state = reducer(
      undefined,
      viewLoaded({
        proposal: '6996',
        layout: {
          columnOrder: ['energy', 'run'],
          columnSizing: { run: 80, energy: 120 },
        },
        lastChangeId: 7,
        pending: [{ change: { columnSizing: { energy: 200 } } }],
      })
    )

    expect(state.columnOrder).toEqual(['energy', 'run'])
    expect(state.columnSizing).toEqual({ run: 80, energy: 200 })
    expect(state.sync.lastChangeId).toBe(7)
    expect(state.sync.confirmed.columnSizing).toEqual({
      run: 80,
      energy: 120,
    })
  })

  // The table skips a name the proposal lacks; dropping it here would drop
  // another tab's setting at the next save.
  test('keeps a name the proposal has no variable for', () => {
    const state = reducer(
      undefined,
      viewLoaded({
        proposal: '6996',
        layout: { columnVisibility: { removed_variable: false } },
        lastChangeId: 1,
        pending: [],
      })
    )

    expect(state.columnVisibility).toEqual({ removed_variable: false })
  })
})

describe('viewChanged', () => {
  const loaded = reducer(
    undefined,
    viewLoaded({
      proposal: '6996',
      layout: { columnSizing: { run: 80 } },
      lastChangeId: 7,
      pending: [],
    })
  )

  test('applies the change and flashes what it showed', () => {
    const state = reducer(
      loaded,
      viewChanged({
        proposal: '6996',
        id: 8,
        change: { columnSizing: { energy: 140 } },
        flash: { columns: ['energy'], groups: [] },
        pending: [],
      })
    )

    expect(state.columnSizing).toEqual({ run: 80, energy: 140 })
    expect(state.view.lastFlash?.columns).toEqual(['energy'])
    expect(state.sync.lastChangeId).toBe(8)
  })

  test("keeps this tab's unsaved changes on top of another tab's", () => {
    const state = reducer(
      loaded,
      viewChanged({
        proposal: '6996',
        id: 8,
        change: { columnSizing: { run: 140 } },
        flash: { columns: ['run'], groups: [] },
        pending: [{ change: { columnSizing: { run: 60 } } }],
      })
    )

    expect(state.columnSizing).toEqual({ run: 60 })
  })

  // The server saved this tab's change after the other tab's, so it wins
  // although its response came back before the other tab's change did.
  test("keeps a saved change on top of another tab's older change", () => {
    const state = reducer(
      loaded,
      viewChanged({
        proposal: '6996',
        id: 8,
        change: { columnSizing: { run: 300 } },
        flash: { columns: ['run'], groups: [] },
        pending: [{ change: { columnSizing: { run: 200 } }, savedAs: 9 }],
      })
    )

    expect(state.columnSizing).toEqual({ run: 200 })
  })

  test('skips a change the tab already holds, as a reconnect replays it', () => {
    const state = reducer(
      loaded,
      viewChanged({
        proposal: '6996',
        id: 7,
        change: { columnSizing: { run: 140 } },
        flash: { columns: ['run'], groups: [] },
        pending: [],
      })
    )

    expect(state).toEqual(loaded)
  })
})

describe('viewRestored', () => {
  // Another tab's change that arrived after the load stays: the refusal
  // drops only this tab's change.
  test('goes back to the view as the server holds it now', () => {
    let state = reducer(
      undefined,
      viewLoaded({
        proposal: '6996',
        layout: { columnSizing: { run: 80 } },
        lastChangeId: 7,
        pending: [{ change: { columnVisibility: { energy: false } } }],
      })
    )
    state = reducer(
      state,
      viewChanged({
        proposal: '6996',
        id: 8,
        change: { columnSizing: { run: 140 } },
        flash: { columns: ['run'], groups: [] },
        pending: [{ change: { columnVisibility: { energy: false } } }],
      })
    )

    state = reducer(state, viewRestored([]))

    expect(state.columnVisibility).toEqual({})
    expect(state.columnSizing).toEqual({ run: 140 })
  })
})
