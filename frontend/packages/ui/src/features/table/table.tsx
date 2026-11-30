import { useCallback, useRef } from 'react'
import { getDefaultZIndex, Stack } from '@mantine/core'

import { VARIABLES } from '#src/constants'
import { ViewStatus } from '#src/components/statuses/view-status'
import { useAppDispatch, useAppSelector } from '#src/app/store/hooks'
import { hasValue, runKey } from '#src/data/table/table-data.transforms'
import { useTableMeta } from '#src/data/table/use-table-meta'
import { useEditable } from '#src/data/table/use-editable'
import { useSaveComment } from '#src/data/table/use-save-comment'
import type { PlotSpec } from '#src/types'
import { cellTooltip } from '#src/features/table/utils/cell-tooltip'
import { summaryAxes } from '#src/features/table/utils/summary-axes'
import { TableToolbar } from '#src/features/table/components/table-toolbar'
import { RunCountItem } from '#src/features/table/components/run-count-item'
import ContextMenu from '#src/features/table/components/context-menu'
import GlideGrid from '#src/features/table/components/glide-grid'
import {
  useTableTooltip,
  type ResolveTooltip,
} from '#src/features/table/hooks/use-table-tooltip'
import { useTableColumns } from '#src/features/table/hooks/use-table-columns'
import { useTableRuns } from '#src/features/table/hooks/use-table-runs'
import { useContextMenu } from '#src/features/table/hooks/use-context-menu'
import type {
  CellId,
  CellMenuArgs,
  CommentEdit,
  HeaderMenuArgs,
  Point,
  RunGridRef,
} from '#src/features/table/types/table.types'
import {
  cellActivated,
  runSelected,
} from '#src/features/table/stores/table.slice'

type TableProps = {
  onPlot: (plot: PlotSpec) => void
  plotWindowLink?: (plot: PlotSpec) => string
}

type ShowPlotMenuOptions = { plot: PlotSpec; subtitle: string }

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
  const editable = useEditable(proposal)
  const saveComment = useSaveComment(proposal)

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

  const resolveTooltip: ResolveTooltip = ({
    run,
    variable,
    normalizedX,
    contentWidth,
  }) => {
    const cell = cellsByKey.get(runKey(run))?.get(variable)
    if (!cell) {
      return undefined
    }

    return cellTooltip(cell, { normalizedX, contentWidth })
  }
  const {
    onCellHovered,
    onCellMouseMove,
    dismiss: dismissTooltip,
    tooltip,
  } = useTableTooltip(resolveTooltip, { suppressed: contextMenu.isOpen })

  // The run number names the row rather than holding a value, so activating it
  // opens the whole run. Activating a comment opens its editor instead.
  const handleCellActivated = ({ run, variable }: CellId) => {
    if (variable === VARIABLES.comment) {
      return
    }

    dispatch(
      variable === VARIABLES.run
        ? runSelected(run)
        : cellActivated({ ...run, variable })
    )
  }

  const handleCommentEdited = (edit: CommentEdit) => {
    void saveComment(edit)
  }

  // Every context menu is a single plot entry placed at the pointer, so the
  // menus differ only in the plot that entry draws.
  const showPlotMenu = (
    position: Point,
    { plot, subtitle }: ShowPlotMenuOptions
  ) => {
    setContextMenu({
      position,
      contents: [
        {
          key: 'plot',
          kind: plot.source,
          title: `Plot: ${plot.source}`,
          subtitle,
          onClick: () => onPlot(plot),
          windowLink: plotWindowLink?.(plot),
        },
      ],
    })
  }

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

    const subtitle = column.title
    const runNumbers = selectedRuns.map((selected) => String(selected.run))

    showPlotMenu(position, {
      plot: { source: 'preview', variables: [variable], runs: runNumbers },
      subtitle,
    })
  }
  const handleHeaderContextMenu = ({
    variable,
    selectedVariables,
    position,
  }: HeaderMenuArgs) => {
    const axes = summaryAxes({ variable, selectedVariables, columnsById })
    if (!axes) {
      return
    }

    const { x, y } = axes
    const subtitle = `${y.title} vs. ${x.title}`

    showPlotMenu(position, {
      plot: { source: 'summary', variables: [x.id, y.id] },
      subtitle,
    })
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
              editable={editable}
              onCommentEdited={handleCommentEdited}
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
