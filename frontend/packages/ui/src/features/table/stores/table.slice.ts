import { createSlice, type PayloadAction } from '@reduxjs/toolkit'
import { isEmpty, isEqual, union, without } from 'lodash-es'

import { resetProposal } from '#src/app/store/actions'
import { VARIABLES } from '#src/constants'
import { runKey } from '#src/data/table/table-data.transforms'
import type { RunId } from '#src/data/table/table-data.types'
import type {
  ChangedColumns,
  Scroll,
} from '#src/features/table/types/table.types'
import type { SelectedCells } from '#src/features/table/utils/grid-selection'

// Shaped by @tanstack/table-core v9: column ids and primitives, nothing derived.
// These key names are the contract, so don't rename them to fit local taste.
type TanstackState = {
  columnVisibility: Record<string, boolean>
  columnOrder: string[]
  columnPinning: { start: string[]; end: string[] }
  columnSizing: Record<string, number>
  rowSelection: Record<string, true>
}

type ColumnFlash = ChangedColumns & { at: number }

// What only means anything mid-session, which TanStack's state slices
// deliberately exclude.
type ViewState = {
  openVariable: string | null
  selectedColumns: string[]
  selectedCells: SelectedCells | null
  lastFlash: ColumnFlash | null
  movedSinceReset: ChangedColumns
  scroll: Scroll
}

type TableState = TanstackState & {
  checkedTags: string[]
  view: ViewState
}

const initialView: ViewState = {
  // The variable the aside is on: a cell of the selected run, or the
  // variable's own details when no run is selected.
  openVariable: null,
  // The grid's column and cell selection, kept here rather than in the grid so
  // it survives the table unmounting. Held by variable and runKey.
  selectedColumns: [],
  selectedCells: null,
  // What the last drop, fit or reset changed and when, on performance.now()'s
  // clock.
  lastFlash: null,
  // Every drop since the order was last reset, which is what a reset moves back.
  movedSinceReset: { columns: [], groups: [] },
  scroll: { x: 0, y: 0 },
}

const initialState: TableState = {
  // Only the user's own choices. An untouched column's default comes from the
  // metadata, in use-column-visibility.ts.
  columnVisibility: {},
  // The user's own column order, empty until they set one: the table follows
  // the order the server sends until then. Variable names only, never groups.
  columnOrder: [],
  // These lead the grid and stay put while it scrolls. Glide freezes a leading
  // run of columns, so `end` is here only because the shape carries it.
  columnPinning: { start: [VARIABLES.proposal, VARIABLES.run], end: [] },
  // Keyed by variable name; a missing one draws at the default width.
  columnSizing: {},
  // Keyed by runKey, so the selection survives the rows moving under it.
  rowSelection: {},
  // Filters columns by a facet, which TanStack's row-filtering columnFilters
  // cannot express.
  checkedTags: [],
  view: initialView,
}

// A click that changed nothing leaves the slot alone, so it cannot cut a flash
// still fading.
function stampFlash(state: TableState, flash: ColumnFlash) {
  if (flash.columns.length !== 0) {
    state.view.lastFlash = flash
  }
}

// Immer hands out a new object on every assignment, so writing unconditionally
// would give every reader of `rowSelection` a fresh reference per click.
function selectRow(state: TableState, key: string) {
  const selected = Object.keys(state.rowSelection)
  if (selected.length !== 1 || selected[0] !== key) {
    state.rowSelection = { [key]: true }
  }
}

function deselectRun(state: TableState) {
  if (!isEmpty(state.rowSelection)) {
    state.rowSelection = {}
  }
  state.view.openVariable = null
}

const slice = createSlice({
  name: 'table',
  initialState,
  // An action names what happened at its source (columnResized, resetProposal);
  // a widget that owns its slot's next value speaks state (setTagChecked).
  reducers: {
    runSelected: (state, action: PayloadAction<RunId>) => {
      selectRow(state, runKey(action.payload))
      state.view.openVariable = null
    },
    runDeselected: (state) => {
      deselectRun(state)
    },
    cellActivated: (
      state,
      action: PayloadAction<RunId & { variable: string }>
    ) => {
      selectRow(state, runKey(action.payload))
      state.view.openVariable = action.payload.variable
    },
    variableOpened: (state, action: PayloadAction<string>) => {
      deselectRun(state)
      state.view.openVariable = action.payload
    },
    selectionCleared: (state) => {
      deselectRun(state)
    },
    gridSelectionChanged: (
      state,
      action: PayloadAction<{
        columns: string[]
        cells: SelectedCells | null
      }>
    ) => {
      const { columns, cells } = action.payload
      // Most changes are cell clicks, which leave the columns alone; see
      // selectRow for why an unchanged value isn't rewritten.
      if (!isEqual(state.view.selectedColumns, columns)) {
        state.view.selectedColumns = columns
      }
      state.view.selectedCells = cells
    },
    setColumnVisibility: (
      state,
      action: PayloadAction<Record<string, boolean>>
    ) => {
      Object.assign(state.columnVisibility, action.payload)
    },
    // Stamped as it is created, so the reducer stays pure and the drop handler
    // passes only what it knows.
    columnMoved: {
      reducer: (
        state,
        action: PayloadAction<{
          order: string[]
          moved: ChangedColumns
          at: number
        }>
      ) => {
        const { order, moved, at } = action.payload
        state.columnOrder = order
        state.view.lastFlash = { ...moved, at }
        const since = state.view.movedSinceReset
        since.columns = union(since.columns, moved.columns)
        since.groups = union(since.groups, moved.groups)
      },
      prepare: (payload: { order: string[]; moved: ChangedColumns }) => ({
        payload: { ...payload, at: performance.now() },
      }),
    },
    columnOrderReset: {
      reducer: (state, action: PayloadAction<{ at: number }>) => {
        if (state.columnOrder.length === 0) {
          return
        }
        state.columnOrder = []
        state.view.lastFlash = {
          ...state.view.movedSinceReset,
          at: action.payload.at,
        }
        state.view.movedSinceReset = initialView.movedSinceReset
      },
      prepare: () => ({ payload: { at: performance.now() } }),
    },
    columnResized: (
      state,
      action: PayloadAction<{ variable: string; width: number }>
    ) => {
      state.columnSizing[action.payload.variable] = action.payload.width
    },
    // Glide answers a fit one column at a time, so useColumnResize compares the
    // widths itself and stamps what changed in one action.
    columnsFitted: {
      reducer: (state, action: PayloadAction<ColumnFlash>) => {
        stampFlash(state, action.payload)
      },
      prepare: (payload: ChangedColumns) => ({
        payload: { ...payload, at: performance.now() },
      }),
    },
    columnWidthsReset: {
      reducer: (state, action: PayloadAction<ColumnFlash>) => {
        if (!isEmpty(state.columnSizing)) {
          state.columnSizing = {}
        }
        stampFlash(state, action.payload)
      },
      prepare: (payload: ChangedColumns) => ({
        payload: { ...payload, at: performance.now() },
      }),
    },
    setTagChecked: (
      state,
      action: PayloadAction<{ tag: string; checked: boolean }>
    ) => {
      const { tag, checked } = action.payload
      // See selectRow for why an unchanged value isn't rewritten.
      if (state.checkedTags.includes(tag) === checked) {
        return
      }

      state.checkedTags = checked
        ? [...state.checkedTags, tag]
        : without(state.checkedTags, tag)
    },
    clearCheckedTags: (state) => {
      // See selectRow for why an unchanged value isn't rewritten.
      if (state.checkedTags.length === 0) {
        return
      }

      state.checkedTags = []
    },
    setViewScroll: (state, action: PayloadAction<Scroll>) => {
      state.view.scroll = action.payload
    },
  },
  extraReducers: (builder) => {
    builder.addCase(resetProposal, () => initialState)
  },
})

export default slice.reducer
export const {
  cellActivated,
  clearCheckedTags,
  columnMoved,
  columnOrderReset,
  columnResized,
  columnsFitted,
  columnWidthsReset,
  gridSelectionChanged,
  runDeselected,
  runSelected,
  selectionCleared,
  setColumnVisibility,
  setTagChecked,
  setViewScroll,
  variableOpened,
} = slice.actions
