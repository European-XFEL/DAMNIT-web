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

// ----------------------------------------------------------------------------
// Selection

export const selectRowSelection = (state: RootState) => state.table.rowSelection

export const selectSelectedColumns = (state: RootState) =>
  state.table.view.selectedColumns

export const selectSelectedCells = (state: RootState) =>
  state.table.view.selectedCells

export const selectActiveVariable = (state: RootState) =>
  state.table.view.activeVariable

// ----------------------------------------------------------------------------
// Tags

export const selectTagSelection = (state: RootState) => state.table.tagSelection
