import { useCallback, useRef, useState } from 'react'
import { getDefaultZIndex, Stack, rem } from '@mantine/core'
import { IconInfoCircle } from '@tabler/icons-react'

import { VARIABLES } from '#src/constants'
import PlotKindIcon from '#src/components/icons/plot-kind-icon'
import { FONT_FAMILY_SANS, FONT_SIZE_DATA } from '#src/styles/fonts'
import { ViewStatus } from '#src/components/statuses/view-status'
import { useAppDispatch, useAppSelector } from '#src/app/store/hooks'
import { hasValue, runKey } from '#src/data/table/table-data.transforms'
import { useTableMeta } from '#src/data/table/use-table-meta'
import { useEditable } from '#src/data/table/use-editable'
import type { PlotSpec } from '#src/types'
import {
  cellTooltip,
  textMeasurer,
} from '#src/features/table/utils/cell-tooltip'
import { summaryAxes } from '#src/features/table/utils/summary-axes'
import { TableToolbar } from '#src/features/table/components/table-toolbar'
import { RunCountItem } from '#src/features/table/components/run-count-item'
import ContextMenu, {
  type ContextMenuEntry,
} from '#src/features/table/components/context-menu'
import GlideGrid from '#src/features/table/components/glide-grid'
import {
  useTableTooltip,
  type ResolveTooltip,
} from '#src/features/table/hooks/use-table-tooltip'
import { useTableColumns } from '#src/features/table/hooks/use-table-columns'
import { useTableRuns } from '#src/features/table/hooks/use-table-runs'
import { useContextMenu } from '#src/features/table/hooks/use-context-menu'
import { useCommentSaves } from '#src/features/table/hooks/use-comment-saves'
import type {
  CellId,
  CellMenuArgs,
  HeaderMenuArgs,
  RunGridRef,
} from '#src/features/table/types/table.types'
import {
  cellActivated,
  variableOpened,
  runSelected,
} from '#src/features/table/stores/table.slice'

type TableProps = {
  onPlot: (plot: PlotSpec) => void
  plotWindowLink?: (plot: PlotSpec) => string
}

function Table({ onPlot, plotWindowLink }: TableProps) {
  const gridRef = useRef<RunGridRef>(null)

  const proposal = useAppSelector((state) => state.metadata.proposal.value)
  const { runs, groups } = useTableMeta()
  const {
    cellsByKey,
    lastUpdatedByKey,
    onVisibleRegionChanged: fetchOnScroll,
    loadErrors,
    retryNow,
  } = useTableRuns(proposal)
  const edit = useEditable(proposal)
  const saveComments = useCommentSaves(proposal)

  const dispatch = useAppDispatch()
  const [contextMenu, setContextMenu] = useContextMenu()
  const { columns: tableColumns, pinnedCount } = useTableColumns()

  const columnsById = new Map(tableColumns.map((column) => [column.id, column]))

  const fitAllColumns = useCallback(() => {
    gridRef.current?.fitAllColumns()
  }, [])
  const resetColumnWidths = useCallback(() => {
    gridRef.current?.resetColumnWidths()
  }, [])

  const [measureText] = useState(() =>
    textMeasurer(`${FONT_SIZE_DATA}px ${FONT_FAMILY_SANS}`)
  )
  const resolveTooltip: ResolveTooltip = ({
    run,
    variable,
    normalizedX,
    contentWidth,
  }) => {
    // A disabled field takes no focus on the canvas, so it says why at the pointer.
    if (edit.status === 'disabled' && variable === VARIABLES.comment) {
      return { kind: 'text', text: edit.reason }
    }

    const cell = cellsByKey.get(runKey(run))?.get(variable)
    if (!cell) {
      return undefined
    }

    return cellTooltip(cell, { normalizedX, contentWidth, measureText })
  }
  const {
    onCellHovered,
    onCellMouseMove,
    dismiss: dismissTooltip,
    tooltip,
  } = useTableTooltip(resolveTooltip, { suppressed: contextMenu.isOpen })

  // The run number names the row rather than holding a value, so it opens the
  // whole run.
  const showCell = ({ run, variable }: CellId) => {
    dispatch(
      variable === VARIABLES.run
        ? runSelected(run)
        : cellActivated({ ...run, variable })
    )
  }

  // Activating a comment opens its editor instead, where the proposal takes
  // edits. A click opens no editor, so it shows the comment like any cell.
  const handleCellActivated = (cell: CellId) => {
    if (cell.variable === VARIABLES.comment && edit.status !== 'hidden') {
      return
    }

    showCell(cell)
  }

  const plotEntry = (plot: PlotSpec, subtitle: string): ContextMenuEntry => ({
    key: 'plot',
    icon: <PlotKindIcon kind={plot.source} size={16} />,
    title: `Plot: ${plot.source}`,
    subtitle,
    onClick: () => onPlot(plot),
    windowLink: plotWindowLink?.(plot),
  })

  const detailsEntry = (variable: string): ContextMenuEntry => ({
    key: 'details',
    icon: (
      <IconInfoCircle
        style={{ width: rem(16), height: rem(16) }}
        stroke={1.5}
        aria-hidden
      />
    ),
    title: 'Variable details',
    onClick: () => dispatch(variableOpened(variable)),
  })

  const handleCellContextMenu = ({
    run,
    variable,
    selectedRuns,
    position,
  }: CellMenuArgs) => {
    // A row whose page has not loaded yet has no data at all, not merely no
    // value: it has nothing to offer a plot either way.
    // TODO: Use extracted data type from the database
    const column = columnsById.get(variable)
    if (!column || !hasValue(cellsByKey.get(runKey(run))?.get(variable))) {
      return
    }

    const runNumbers = selectedRuns.map((selected) => String(selected.run))
    const plot = plotEntry(
      { source: 'preview', variables: [variable], runs: runNumbers },
      column.title
    )
    setContextMenu({ position, contents: [plot] })
  }
  const handleHeaderContextMenu = ({
    variable,
    selectedVariables,
    position,
  }: HeaderMenuArgs) => {
    if (!columnsById.has(variable)) {
      return
    }

    const axes = summaryAxes({ variable, selectedVariables, columnsById })
    const summaryPlot =
      axes &&
      plotEntry(
        { source: 'summary', variables: [axes.x.id, axes.y.id] },
        `${axes.y.title} vs. ${axes.x.title}`
      )
    const contents = [summaryPlot, detailsEntry(variable)].filter(
      (entry) => entry !== undefined
    )

    setContextMenu({ position, contents })
  }

  return (
    <>
      {!tableColumns.length ? null : (
        <Stack w="100%" h="100%" gap={0}>
          <TableToolbar
            onFitAllColumns={fitAllColumns}
            onResetColumnWidths={resetColumnWidths}
          />
          <>
            <GlideGrid
              ref={gridRef}
              columns={tableColumns}
              pinnedCount={pinnedCount}
              groups={groups}
              runs={runs}
              cellsByKey={cellsByKey}
              lastUpdatedByKey={lastUpdatedByKey}
              onVisibleRegionChanged={fetchOnScroll}
              onScroll={dismissTooltip}
              onCellHovered={onCellHovered}
              onCellMouseMove={onCellMouseMove}
              onCellActivated={handleCellActivated}
              onShowCell={showCell}
              editStatus={edit.status}
              onCommentsEdited={(edits, options) =>
                void saveComments(edits, options)
              }
              onCellContextMenu={handleCellContextMenu}
              onHeaderContextMenu={handleHeaderContextMenu}
            />
            {tooltip}
            <ContextMenu {...contextMenu} />
            {/* Glide places its cell editor at the cell's viewport point, so
                the portal sits at the viewport's corner. */}
            <div
              id="portal"
              style={{
                position: 'fixed',
                left: 0,
                top: 0,
                zIndex: getDefaultZIndex('popover'),
              }}
            />
          </>
          <ViewStatus>
            <RunCountItem
              runs={runs}
              loadErrors={loadErrors}
              onTryAgain={retryNow}
            />
          </ViewStatus>
        </Stack>
      )}
    </>
  )
}

export default Table
