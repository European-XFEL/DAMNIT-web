import {
  forwardRef,
  useCallback,
  useImperativeHandle,
  useMemo,
  useRef,
  type ForwardedRef,
} from 'react'
import {
  blend,
  CompactSelection,
  DataEditorCore,
  getDefaultTheme,
  ImageWindowLoaderImpl,
  sprites,
  withAlpha,
  type BaseDrawArgs,
  type CellClickedEventArgs,
  type DataEditorRef,
  type DrawCellCallback,
  type DrawHeaderCallback,
  type EditableGridCell,
  type GridKeyEventArgs,
  type GridMouseEventArgs,
  type GridSelection,
  type GroupHeaderClickedEventArgs,
  type HeaderClickedEventArgs,
  type Item,
  type Rectangle,
  type Theme,
} from '@glideapps/glide-data-grid'
import { useMantineTheme } from '@mantine/core'
import { isEqual } from 'lodash-es'

import { VARIABLES } from '#src/constants'
import { useAppDispatch, useAppSelector } from '#src/app/store/hooks'
import { runKey } from '#src/data/table/table-data.transforms'
import type { SaveCommentArgs } from '#src/data/table/use-save-comment'
import { commentText } from '#src/data/table/user-values'
import { FONT_FAMILY_SANS, FONT_SIZE_DATA, FONT_SIZES } from '#src/styles/fonts'
import {
  asOneLine,
  commentCell,
  errorCell,
  FIELD_INSET,
  FIELD_TEXT_END,
  getCell,
  GRID_RENDERERS,
  isCommentCell,
  makeCellRenderers,
  numberCell,
  textCell,
  textWidth,
} from '#src/features/table/utils/cells'
import { pointerInContent } from '#src/utils/sparkline'
import { getColumnTitle, getGroupTitle } from '#src/data/table/column-title'
import { leftBorder } from '#src/features/table/utils/column-lines'
import {
  selectedCommentRows,
  unloadedRows,
  type CommentRowEdit,
} from '#src/features/table/utils/comment-paste'
import {
  DEFAULT_COLUMN_WIDTH,
  MAX_FIT_WIDTH,
} from '#src/features/table/utils/column-widths'
import { useRehoverAtCursor } from '#src/features/table/hooks/use-rehover-at-cursor'
import { useScrollToView } from '#src/features/table/hooks/use-scroll-to-view'
import { useColumnResize } from '#src/features/table/hooks/use-column-resize'
import { useColumnFlash } from '#src/features/table/hooks/use-column-flash'
import { useSelectedRun } from '#src/features/table/hooks/use-selected-run'
import type {
  CellId,
  RunGridProps,
  RunGridRef,
} from '#src/features/table/types/table.types'
import {
  toCurrent,
  toSelectedCells,
  toSelectedRun,
  type ColumnIndex,
  type RowIndex,
} from '#src/features/table/utils/grid-selection'
import {
  selectRowSelection,
  selectSelectedCells,
  selectSelectedColumns,
} from '#src/features/table/stores/table.selectors'
import {
  gridSelectionChanged,
  runSelected,
  selectionCleared,
} from '#src/features/table/stores/table.slice'

// Matches the row height of desktop DAMNIT, the spreadsheet where these users
// already read their runs.
const ROW_HEIGHT = 30

// One row tall, as a spreadsheet's column header is.
const HEADER_HEIGHT = 30

// Shorter than the title row below it: Glide paints both rows in the same
// font on the same background, so height is the only lever left.
const GROUP_HEADER_HEIGHT = 24

// Glide draws in px: its defaults scaled by the theme's 6%, the marker lifted
// to the 12 px floor, and headers at 500 to sit a step over the cells.
const GRID_FONTS: Partial<Theme> = {
  fontFamily: FONT_FAMILY_SANS,
  baseFontStyle: `${FONT_SIZE_DATA}px`,
  headerFontStyle: `500 ${FONT_SIZE_DATA}px`,
  markerFontStyle: `${FONT_SIZES.xxs}px`,
}

type PaintInnerLineOptions = { rect: Rectangle; color: string }

// Starts under the row line, which a one-cell repaint leaves standing. Without
// the restore, Glide's cached fill style would draw the next cell's text in it.
function paintInnerLine(
  ctx: CanvasRenderingContext2D,
  { rect, color }: PaintInnerLineOptions
) {
  ctx.save()
  ctx.fillStyle = color
  ctx.fillRect(rect.x, rect.y + 1, 1, rect.height - 1)
  ctx.restore()
}

// Inset from the cell's edges, where Glide draws the focus ring, and on half
// pixels so the 1 px outline lands on one row of pixels.
function traceField(ctx: CanvasRenderingContext2D, rect: Rectangle) {
  ctx.beginPath()
  ctx.roundRect(
    rect.x + FIELD_INSET.side + 0.5,
    rect.y + FIELD_INSET.top + 0.5,
    rect.width - 2 * FIELD_INSET.side - 1,
    rect.height - FIELD_INSET.top - FIELD_INSET.bottom - 1,
    4
  )
}

type PaintFieldOptions = { rect: Rectangle; color: string }

function paintFieldGround(
  ctx: CanvasRenderingContext2D,
  { rect, color }: PaintFieldOptions
) {
  ctx.save()
  ctx.fillStyle = color
  traceField(ctx, rect)
  ctx.fill()
  ctx.restore()
}

function paintFieldOutline(
  ctx: CanvasRenderingContext2D,
  { rect, color }: PaintFieldOptions
) {
  ctx.save()
  ctx.strokeStyle = color
  ctx.lineWidth = 1
  traceField(ctx, rect)
  ctx.stroke()
  ctx.restore()
}

type DrawInsideFieldOptions = { rect: Rectangle; drawContent: () => void }

// The text starts 8 px inside the outline, where the editor's text opens, and
// stops short of its right edge, so a long comment no longer runs through it.
function drawInsideField(
  ctx: CanvasRenderingContext2D,
  { rect, drawContent }: DrawInsideFieldOptions
) {
  ctx.save()
  ctx.beginPath()
  ctx.rect(
    rect.x,
    rect.y,
    rect.width - FIELD_INSET.side - FIELD_TEXT_END,
    rect.height
  )
  ctx.clip()
  ctx.translate(FIELD_INSET.side, 0)
  drawContent()
  ctx.restore()
}
// Glide gives a click relative to its cell; the menu wants the viewport point.
function toClientPoint(event: CellClickedEventArgs | HeaderClickedEventArgs) {
  return {
    x: event.bounds.x + event.localEventX,
    y: event.bounds.y + event.localEventY,
  }
}

function GlideGrid(
  {
    columns: tableColumns,
    pinnedCount,
    groups,
    runs,
    cellsByKey,
    lastUpdatedByKey,
    onVisibleRegionChanged,
    onScroll,
    onCellHovered,
    onCellMouseMove,
    onCellActivated,
    onShowCell,
    editStatus,
    onCommentsEdited,
    onCellContextMenu,
    onHeaderContextMenu,
  }: RunGridProps,
  ref: ForwardedRef<RunGridRef>
) {
  const tableRef = useRef<DataEditorRef>(null)

  const dispatch = useAppDispatch()
  const {
    onVisibleRegionChanged: scrollToViewHandler,
    scrollX,
    scrollY,
  } = useScrollToView(tableRef)
  const rehoverAtCursor = useRehoverAtCursor()
  const {
    columnSizing,
    onColumnResize,
    onColumnResizeStart,
    onColumnResizeEnd,
    fitAllColumns,
    resetColumnWidths,
  } = useColumnResize(tableRef, tableColumns)
  useImperativeHandle(ref, () => ({ fitAllColumns, resetColumnWidths }), [
    fitAllColumns,
    resetColumnWidths,
  ])
  const theme = useMantineTheme()

  // What the grid draws: the title without the level its group header already
  // shows. Everywhere else keeps the whole title, plot labels included.
  // Glide's accessibility mirror has one header row and no group bar, so a
  // screen reader hears this stripped title with nothing to disambiguate it.
  const gridColumns = useMemo(
    () =>
      tableColumns.map((column) => ({
        ...column,
        title: getColumnTitle(column, groups),
        width: columnSizing[column.id] ?? DEFAULT_COLUMN_WIDTH,
      })),
    [tableColumns, groups, columnSizing]
  )

  // The box over the ungrouped columns carries no label, so a click on it means
  // nothing. Glide would otherwise select the whole run, pinned Run included.
  const handleGroupHeaderClicked = (
    col: number,
    event: GroupHeaderClickedEventArgs
  ) => {
    if (!tableColumns[col]?.group) {
      event.preventDefault()
    }
  }

  // Glyph and ring colors resolved from the live theme; dark mode plugs in here.
  const renderers = useMemo(
    () =>
      makeCellRenderers({
        errorColors: {
          error: theme.colors.red[6],
          missing: theme.colors.gray[5],
          skipped: theme.colors.gray[5],
        },
        ringColor: theme.colors.gray[7],
        sparklineWidth: DEFAULT_COLUMN_WIDTH,
      }),
    [theme]
  )
  // The core editor takes Glide's renderers from here, so it also takes the
  // image loader and header icons the default editor would add.
  const imageWindowLoader = useMemo(() => new ImageWindowLoaderImpl(), [])

  // Glide paints from resolved colors, not CSS variables, so its header and
  // group bar take the gray ramp the rest of the chrome is on.
  const gridTheme = useMemo<Partial<Theme>>(
    () => ({
      ...GRID_FONTS,
      bgHeader: theme.colors.gray[0],
      bgHeaderHovered: theme.colors.gray[1],
      bgHeaderHasFocus: theme.colors.gray[2],
      // Glide draws the group band's separators, the pinned edge and every
      // vertical line in borderColor; the rows take the lighter one.
      borderColor: theme.colors.gray[3],
      horizontalBorderColor: theme.colors.gray[2],
      textDark: theme.black,
      textHeader: theme.black,
      // A group name is a label over its columns, the treatment it already has
      // in the popover and the nav.
      textGroupHeader: theme.colors.gray[7],
      accentColor: theme.colors.indigo[7],
    }),
    [theme]
  )

  // Glide fills the row numbers with the cell background, so they take the
  // header's gray here, and the index reads in the secondary gray.
  const rowMarkers = useMemo(
    () => ({
      kind: 'clickable-number' as const,
      theme: {
        bgCell: theme.colors.gray[0],
        textLight: theme.colors.gray[7],
      },
    }),
    [theme]
  )

  // Row layout is the server-ordered run list; a cell's value is looked up by
  // the run's identity from the normalized cache.
  const getContent = useCallback(
    ([col, row]: Item) => {
      const identity = runs[row]
      const variable = tableColumns[col]?.id

      if (variable === VARIABLES.run) {
        return numberCell(identity?.run)
      }

      if (!identity) {
        return textCell('')
      }

      const key = runKey(identity)
      const runCells = cellsByKey.get(key)
      // The run's page has not loaded, so even its comment is not known yet.
      if (!runCells) {
        return textCell('')
      }

      const cell = runCells.get(variable)
      if (cell?.error) {
        return errorCell(cell.error)
      }

      // A run nobody commented on has no comment cell, and still takes one.
      if (variable === VARIABLES.comment) {
        return commentCell(cell?.summary.value, {
          editStatus,
          run: identity,
          lastUpdated: lastUpdatedByKey.get(key),
        })
      }

      if (!cell) {
        return textCell('')
      }

      return getCell({
        value: cell.summary.value,
        dtype: cell.summary.dtype,
        options: { lastUpdated: lastUpdatedByKey.get(key) },
      })
    },
    [tableColumns, runs, cellsByKey, lastUpdatedByKey, editStatus]
  )

  const selectedColumns = useAppSelector(selectSelectedColumns)
  const selectedCells = useAppSelector(selectSelectedCells)
  const rowSelection = useAppSelector(selectRowSelection)
  const selectedRun = useSelectedRun()

  const toCellId = ([col, row]: Item): CellId | undefined => {
    const run = runs[row]
    const variable = tableColumns[col]?.id
    if (!run || !variable) {
      return undefined
    }

    return { run, variable }
  }

  const toHoveredCell = (args: GridMouseEventArgs) => {
    if (args.kind !== 'cell') {
      return undefined
    }

    const cell = toCellId(args.location)
    if (!cell) {
      return undefined
    }

    // The draw's rect is the column's width; Glide's bounds add the grid line.
    const width = gridColumns[args.location[0]].width
    const padding =
      gridTheme.cellHorizontalPadding ?? getDefaultTheme().cellHorizontalPadding
    const field = editStatus !== 'hidden' && cell.variable === VARIABLES.comment

    return {
      ...cell,
      bounds: args.bounds,
      ...pointerInContent(args.localEventX, {
        left: padding,
        width: width - 2 * padding,
      }),
      contentWidth: textWidth(width, { padding, field }),
    }
  }

  // A row marker clicked off and the last column unselected reach Glide's
  // change handler as the same empty selection; only the header takes Ctrl/Cmd.
  const pointerOnHeader = useRef(false)
  const handleGridItemHovered = (args: GridMouseEventArgs) => {
    pointerOnHeader.current =
      (args.kind === 'header' || args.kind === 'group-header') && !args.isTouch
    onCellHovered(toHoveredCell(args))
  }
  const handleGridMouseMove = (args: GridMouseEventArgs) => {
    onCellMouseMove(toHoveredCell(args))
  }

  // Glide reports a key's selection change before its keydown returns, so the
  // flag marks exactly that change, whatever the pointer rests on.
  const keyPressed = useRef(false)

  // Kept apart from the selection below: the two indices turn over with the
  // table, while the selection turns over with every click and every mouse-move
  // of a range drag, and rebuilding a row per run on each of those is wasted.
  const columnIndex = useMemo<ColumnIndex>(
    () => new Map(tableColumns.map((column, index) => [column.id, index])),
    [tableColumns]
  )
  const rowIndex = useMemo<RowIndex>(
    () => new Map(runs.map((identity, index) => [runKey(identity), index])),
    [runs]
  )

  const gridSelection = useMemo<GridSelection>(() => {
    let columns = CompactSelection.empty()
    for (const variable of selectedColumns) {
      const index = columnIndex.get(variable)
      if (index != null) {
        columns = columns.add(index)
      }
    }

    // The highlight follows the selected run rather than the row it sat on, so
    // a run arriving above it cannot slide it onto its neighbor.
    let rows = CompactSelection.empty()
    for (const key of Object.keys(rowSelection)) {
      const index = rowIndex.get(key)
      if (index != null) {
        rows = rows.add(index)
      }
    }

    return {
      columns,
      rows,
      current: toCurrent(selectedCells, columnIndex, rowIndex),
    }
  }, [columnIndex, rowIndex, selectedColumns, rowSelection, selectedCells])

  const commentColumn = columnIndex.get(VARIABLES.comment)

  // A selected Comment field draws as a focused input, so Glide's ring around
  // the current cell gives way to its border. A row selected whole does not.
  const focusedComments = useMemo(
    () =>
      editStatus === 'enabled' && commentColumn !== undefined
        ? new Set(selectedCommentRows(gridSelection.current, commentColumn))
        : new Set<number>(),
    [editStatus, commentColumn, gridSelection]
  )
  const currentIsField =
    editStatus === 'enabled' && gridSelection.current?.cell[0] === commentColumn

  const {
    highlightRegions,
    drawHeader: drawFlashHeader,
    groupThemes,
  } = useColumnFlash(columnIndex, runs.length)

  // A spreadsheet's grid in two strengths: Glide's own line at the table's and
  // the groups' edges, and a fainter one painted everywhere else.
  const leftBorderOf = useCallback(
    (col: number) => leftBorder(col, { columns: tableColumns, pinnedCount }),
    [tableColumns, pinnedCount]
  )
  const hasVerticalBorder = useCallback(
    (col: number) => leftBorderOf(col) === 'edge',
    [leftBorderOf]
  )

  // One gray at two strengths: gray.0 over white, gray.2 over the header's
  // gray.0, and a shade darker than any selected or flashed fill.
  const innerCellLine = withAlpha(theme.colors.gray[6], 0.055)
  const innerHeaderLine = withAlpha(theme.colors.gray[6], 0.12)
  // The border every Mantine input in the app has, though its 1.5:1 is under
  // the 3:1 WCAG 1.4.11 asks where an outline alone marks an input.
  const fieldOutline = theme.colors.gray[4]
  const focusedOutline = theme.colors.indigo[7]
  // Mantine's disabled ground, without its fade, so the comment stays in ink.
  const fieldGround =
    editStatus === 'disabled' ? theme.colors.gray[1] : theme.white

  // A cell's line is blended to an opaque color, since a one-cell repaint
  // does not clear that pixel first; Glide refills the whole header every time.
  const drawCell = useCallback<DrawCellCallback>(
    (args, drawContent) => {
      // Glide hands this callback its renderers' draw args, fill included,
      // though the callback's type leaves the fill out.
      const { ctx, rect, col, row, cellFillColor } = args as BaseDrawArgs
      const isField =
        editStatus !== 'hidden' && tableColumns[col]?.id === VARIABLES.comment
      if (isField) {
        paintFieldGround(ctx, { rect, color: fieldGround })
        drawInsideField(ctx, { rect, drawContent })
      } else {
        drawContent()
      }

      if (leftBorderOf(col) === 'inner') {
        // A selected row's fill arrives translucent, painted over the cell's own.
        const fill = blend(cellFillColor, args.theme.bgCell)
        paintInnerLine(ctx, { rect, color: blend(innerCellLine, fill) })
      }

      if (isField) {
        paintFieldOutline(ctx, {
          rect,
          color: focusedComments.has(row) ? focusedOutline : fieldOutline,
        })
      }
    },
    [
      leftBorderOf,
      innerCellLine,
      editStatus,
      tableColumns,
      fieldGround,
      fieldOutline,
      focusedOutline,
      focusedComments,
    ]
  )
  const drawHeader = useCallback<DrawHeaderCallback>(
    (args, drawContent) => {
      if (drawFlashHeader) {
        drawFlashHeader(args, drawContent)
      } else {
        drawContent()
      }

      if (leftBorderOf(args.columnIndex) === 'inner') {
        paintInnerLine(args.ctx, { rect: args.rect, color: innerHeaderLine })
      }
    },
    [drawFlashHeader, leftBorderOf, innerHeaderLine]
  )

  // Glide would paint the raw group key, and it asks per visible column on every
  // paint, so the labels resolve once here. `''` is an ungrouped column.
  const groupDetails = useMemo(() => {
    const details: Record<
      string,
      { name: string; overrideTheme?: Partial<Theme> }
    > = { '': { name: '' } }
    for (const name of Object.keys(groups)) {
      details[name] = {
        name: getGroupTitle(name, groups),
        overrideTheme: groupThemes?.[name],
      }
    }

    return details
  }, [groups, groupThemes])

  // Glide reads each band's theme from here, but a new identity alone repaints
  // nothing; the flash's new highlightRegions each frame does that.
  const getGroupDetails = useCallback(
    (group: string) => groupDetails[group] ?? { name: group },
    [groupDetails]
  )

  // Highlight the row of the current cell in Glide's selected-row tint, without
  // selecting the run (which would open the aside).
  const focusedRow = gridSelection.current?.cell[1]
  const focusedRowTheme = useMemo<Partial<Theme>>(
    () => ({ bgCell: blend(getDefaultTheme().accentLight, theme.white) }),
    [theme]
  )
  const getRowThemeOverride = useCallback(
    (row: number) =>
      row === focusedRow && !gridSelection.rows.hasIndex(row)
        ? focusedRowTheme
        : undefined,
    [focusedRow, focusedRowTheme, gridSelection.rows]
  )

  const handleGridSelectionChange = (newSelection: GridSelection) => {
    const { columns, current } = newSelection

    const nextRun = toSelectedRun(newSelection, {
      runs,
      selectedRun,
      keyPressed: keyPressed.current,
      pointerOnHeader: pointerOnHeader.current,
    })
    if (nextRun == null) {
      if (selectedRun) {
        dispatch(selectionCleared())
      }
    } else if (selectedRun == null || runKey(nextRun) !== runKey(selectedRun)) {
      dispatch(runSelected(nextRun))
    }

    // If the aside is open and a key moved the current cell, update the aside
    // the same way a click does.
    const movedTo = current?.cell
    const movedToCell = movedTo && toCellId(movedTo)
    if (
      keyPressed.current &&
      selectedRun != null &&
      movedToCell &&
      !isEqual(movedTo, gridSelection.current?.cell)
    ) {
      onShowCell(movedToCell)
    }

    // Clear range stack if cells from the other column are currently selected
    const rangeStack =
      current && current.rangeStack.length !== 0
        ? current.cell[0] !== current.rangeStack[0].x
          ? []
          : current.rangeStack.filter(
              (range) => !isEqual(current.cell, [range.x, range.y])
            )
        : undefined

    dispatch(
      gridSelectionChanged({
        columns: columns
          .toArray()
          .map((index) => tableColumns[index]?.id)
          .filter((variable) => variable != null),
        cells: current
          ? toSelectedCells(
              { ...current, ...(rangeStack && { rangeStack }) },
              tableColumns,
              runs
            )
          : null,
      })
    )
  }

  const handleCellActivated = (item: Item) => {
    const cell = toCellId(item)
    if (cell) {
      onCellActivated(cell)
    }
  }

  // Glide's editor changes only `data`, so `displayData` still holds the
  // comment as the edit found it, and `run` the run it was opened on.
  const handleCellEdited = (_item: Item, value: EditableGridCell) => {
    if (!isCommentCell(value)) {
      return
    }

    const text = asOneLine(value.data)
    if (text === value.displayData) {
      return
    }

    onCommentsEdited([{ run: value.run, text, previous: value.stored }])
  }

  // Glide would clear each selected comment as its own save; this clears them
  // as one, with one notice and one Undo, as a paste does.
  const handleDelete = () => {
    if (editStatus === 'enabled' && commentColumn !== undefined) {
      editComments(
        selectedCommentRows(gridSelection.current, commentColumn).map(
          (row) => ({ row, text: '' })
        )
      )
    }

    return false
  }

  const editComments = (rowEdits: CommentRowEdit[]) => {
    const edits: SaveCommentArgs[] = []
    for (const { row, text } of rowEdits) {
      const run = runs[row]
      const cells = cellsByKey.get(runKey(run))
      // A run whose page has not loaded has no known comment to start from.
      if (cells === undefined) {
        continue
      }

      const previous = commentText(cells.get(VARIABLES.comment)?.summary.value)
      if (text !== previous) {
        edits.push({ run, text, previous })
      }
    }

    const { rows, lines } = unloadedRows(rowEdits, {
      isLoaded: (row) => cellsByKey.has(runKey(runs[row])),
    })
    if (rows.length !== 0) {
      onCommentsEdited(edits, {
        unloaded: { runs: rows.map((row) => runs[row]), lines },
      })
    } else if (edits.length !== 0) {
      onCommentsEdited(edits)
    }
  }

  const handleGridKeyDown = (event: GridKeyEventArgs) => {
    keyPressed.current = true
    queueMicrotask(() => {
      keyPressed.current = false
    })

    // Our Glide patch opens one selected comment on Backspace, as an input
    // would; several clear as one save, as Delete clears them.
    if (
      event.key === 'Backspace' &&
      !event.ctrlKey &&
      !event.metaKey &&
      commentColumn !== undefined &&
      selectedCommentRows(gridSelection.current, commentColumn).length > 1
    ) {
      event.cancel()
      handleDelete()
    }
  }

  // If the aside is open, a plain click moves it to the clicked cell. The row
  // marker (column -1) is handled by the grid selection instead. Ctrl/Cmd-clicks
  // add to the cell selection and Shift-clicks leave it unchanged, so neither
  // should move the aside.
  const handleCellClicked = (item: Item, event: CellClickedEventArgs) => {
    const withModifier = event.shiftKey || event.ctrlKey || event.metaKey
    // One click opens a comment, so these keep a way to select it for a copy,
    // a paste or a Delete.
    if (withModifier && item[0] === commentColumn) {
      event.preventDefault()
    }

    if (
      selectedRun == null ||
      item[0] < 0 ||
      event.button !== 0 ||
      withModifier
    ) {
      return
    }

    const cell = toCellId(item)
    if (cell) {
      onShowCell(cell)
    }
  }

  const handleCellContextMenu = (
    [col, row]: Item,
    event: CellClickedEventArgs
  ) => {
    event.preventDefault()
    tableRef.current?.focus()

    // As in the header menu, the run selection is left alone: right-clicking
    // opens a menu, it does not close the aside.
    let selectedCell = gridSelection.current?.cell ?? []
    let selectedRange = gridSelection.current?.rangeStack ?? []

    if (
      !isEqual(selectedCell, [col, row]) &&
      !selectedRange.some((rect) => rect.x === col && rect.y === row)
    ) {
      selectedCell = [col, row]
      selectedRange = []

      dispatch(
        gridSelectionChanged({
          columns: [],
          cells: toSelectedCells(
            {
              cell: selectedCell,
              rangeStack: selectedRange,
              range: { x: col, y: row, width: 1, height: 1 },
            },
            tableColumns,
            runs
          ),
        })
      )
    }

    const cell = toCellId([col, row])
    if (!cell) {
      return
    }

    const selectedRows = [
      selectedCell[1],
      ...selectedRange.map((rect) => rect.y),
    ]
    onCellContextMenu({
      ...cell,
      selectedRuns: selectedRows
        .map((index) => (index == null ? undefined : runs[index]))
        .filter((selected) => selected != null),
      position: toClientPoint(event),
    })
  }
  const handleHeaderContextMenu = (
    col: number,
    event: HeaderClickedEventArgs
  ) => {
    event.preventDefault()
    // Glide focuses itself on a left click only, and the menu hands focus back
    // to whatever had it, so a right-click takes it here as a click would.
    tableRef.current?.focus()

    // The row-marker header arrives as -1. Glide guards the group bar against
    // it but not this one, and it has nothing to select or plot.
    const column = tableColumns[col]
    if (col < 0 || !column) {
      return
    }

    // Right-clicking outside the selection replaces it, so the menu reads the
    // selection it is about to show rather than the one it is replacing. The
    // run selection is left alone: it says which run the aside is showing, and
    // opening a menu is not a reason to close that.
    const isSelected = gridSelection.columns.hasIndex(col)
    if (!isSelected) {
      dispatch(gridSelectionChanged({ columns: [column.id], cells: null }))
    }

    const columnSelection = isSelected ? gridSelection.columns.toArray() : [col]
    onHeaderContextMenu({
      variable: column.id,
      selectedVariables: columnSelection
        .map((index) => tableColumns[index]?.id)
        .filter((variable) => variable != null),
      position: toClientPoint(event),
    })
  }

  const lastVisibleRegionRef = useRef<{
    rect: Rectangle
    tx: number
    ty: number
  } | null>(null)
  const handleVisibleRegionChange = useCallback(
    (rect: Rectangle, tx?: number, ty?: number) => {
      onVisibleRegionChanged(rect)
      scrollToViewHandler(rect)

      const previous = lastVisibleRegionRef.current
      const nextTx = tx ?? 0
      const nextTy = ty ?? 0
      // tx/ty catch sub-cell smooth-scroll where rect.x/y stay unchanged.
      const scrolled =
        !previous ||
        previous.rect.x !== rect.x ||
        previous.rect.y !== rect.y ||
        previous.tx !== nextTx ||
        previous.ty !== nextTy
      lastVisibleRegionRef.current = { rect, tx: nextTx, ty: nextTy }

      // The rehover waits a frame, so whatever onScroll closed has gone by
      // then and the mousemove reaches the grid.
      if (scrolled) {
        onScroll()
        rehoverAtCursor()
      }
    },
    [onVisibleRegionChanged, scrollToViewHandler, onScroll, rehoverAtCursor]
  )

  return (
    <DataEditorCore
      ref={tableRef}
      theme={gridTheme}
      columns={gridColumns}
      highlightRegions={highlightRegions}
      drawHeader={drawHeader}
      getRowThemeOverride={getRowThemeOverride}
      drawCell={drawCell}
      getGroupDetails={getGroupDetails}
      rowHeight={ROW_HEIGHT}
      headerHeight={HEADER_HEIGHT}
      groupHeaderHeight={GROUP_HEADER_HEIGHT}
      verticalBorder={hasVerticalBorder}
      onGroupHeaderClicked={handleGroupHeaderClicked}
      // Glide suppresses the native menu only when a consumer asks it
      // to, and the group bar has nothing of its own to offer.
      onGroupHeaderContextMenu={(_col, event) => event.preventDefault()}
      getCellContent={getContent}
      onColumnResize={onColumnResize}
      onColumnResizeStart={onColumnResizeStart}
      onColumnResizeEnd={onColumnResizeEnd}
      // Lets Glide measure the visible cells, which is what its
      // built-in double-click fit needs.
      getCellsForSelection={true}
      // Copy rides along with the line above, and a column copy asks for
      // every run, which pagination has not fetched, so a paste is short.
      maxColumnAutoWidth={MAX_FIT_WIDTH}
      // Glide's macOS default adds Backspace, which the key handler above
      // keeps for one comment's last letter.
      keybindings={{ copy: false, delete: 'Delete' }}
      onDelete={handleDelete}
      // No cell here sets a span, so Glide's scan for one would read
      // cells on every selection change and throw the answer away.
      spanRangeBehavior="allowPartial"
      rows={runs.length}
      rowSelect="single"
      rowMarkers={rowMarkers}
      gridSelection={gridSelection}
      onGridSelectionChange={handleGridSelectionChange}
      // Escape or a click on nothing, which unselecting a column is not.
      onSelectionCleared={() => dispatch(selectionCleared())}
      onCellClicked={handleCellClicked}
      onCellActivated={handleCellActivated}
      onCellEdited={handleCellEdited}
      // The field's own border shows the focus, as an input's does.
      drawFocusRing={!currentIsField}
      rangeSelect="multi-cell"
      onCellContextMenu={handleCellContextMenu}
      onHeaderContextMenu={handleHeaderContextMenu}
      onItemHovered={handleGridItemHovered}
      onMouseMove={handleGridMouseMove}
      onKeyDown={handleGridKeyDown}
      freezeColumns={pinnedCount}
      renderers={GRID_RENDERERS}
      customRenderers={renderers}
      headerIcons={sprites}
      imageWindowLoader={imageWindowLoader}
      onVisibleRegionChanged={handleVisibleRegionChange}
      scrollOffsetX={scrollX}
      scrollOffsetY={scrollY}
    />
  )
}

export default forwardRef(GlideGrid)
