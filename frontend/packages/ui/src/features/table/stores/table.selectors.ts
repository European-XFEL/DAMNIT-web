import { isEmpty } from 'lodash-es'

import type { RootState } from '#src/app/store/types'

// ----------------------------------------------------------------------------
// Columns

export const selectColumnVisibility = (state: RootState) =>
  state.table.columnVisibility

export const selectColumnPinning = (state: RootState) =>
  state.table.columnPinning

export const selectColumnOrder = (state: RootState) => state.table.columnOrder

export const selectColumnSizing = (state: RootState) => state.table.columnSizing

export const selectViewScroll = (state: RootState) => state.table.view.scroll

export const selectLastFlash = (state: RootState) => state.table.view.lastFlash

export const selectSync = (state: RootState) => state.table.sync

// ----------------------------------------------------------------------------
// Selection

export const selectRowSelection = (state: RootState) => state.table.rowSelection

export const selectSelectedColumns = (state: RootState) =>
  state.table.view.selectedColumns

export const selectSelectedCells = (state: RootState) =>
  state.table.view.selectedCells

export const selectOpenVariable = (state: RootState) =>
  state.table.view.openVariable

// With a run selected, the open variable is a cell of that run, so only one
// opened with no run shows its own details.
export const selectDetailsVariable = (state: RootState) =>
  isEmpty(state.table.rowSelection) ? state.table.view.openVariable : null

// ----------------------------------------------------------------------------
// Tags

export const selectCheckedTags = (state: RootState) => state.table.checkedTags
