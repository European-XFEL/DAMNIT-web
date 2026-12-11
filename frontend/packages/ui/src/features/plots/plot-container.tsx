import { useMemo, useState } from 'react'
import { Code, Image, rem, Skeleton, Stack, Text } from '@mantine/core'
import cx from 'clsx'

import { useAppSelector } from '#src/app/store/hooks'
import { ViewStatus } from '#src/components/statuses/view-status'
import { useTableMeta } from '#src/data/table/use-table-meta'
import ComputedItem from '#src/features/plots/components/computed-item'
import FailedPlotAlert from '#src/features/plots/components/failed-plot-alert'
import RunLimitItem from '#src/features/plots/components/run-limit-item'
import SingleRunItem from '#src/features/plots/components/single-run-item'
import { useGrowPopup } from '#src/features/plots/hooks/use-grow-popup'
import type { Size } from '#src/utils/popup'
import UnableToDisplayAlert from '#src/components/feedback/unable-to-display-alert'
import type { PlotSpec } from '#src/types'

import Plot from './plot'
import classes from './plot.module.css'
import { PREVIEW_RUN_LIMIT } from './plots.constants'
import PreviewChunkLoader from './preview-chunk-loader'
import { useSummaryPlotData } from './use-summary-plot-data'
import { usePreviewPlotData } from './use-preview-plot-data'
import { plotRunIds } from './utils'

// The own width stays in rem, as Mantine's w gave it, so a popup grown to the
// figure by popupSizeForPlot still fits it.
function figureVars([height, width]: [number, number]) {
  return { '--own-width': rem(width), '--ratio': width / height }
}

type PlotContainerProps = {
  plot: PlotSpec
  popupFrame: Size
}

function PlotContainer({ plot, popupFrame }: PlotContainerProps) {
  const proposal = useAppSelector((state) => state.metadata.proposal.value)
  const { runs: allRuns } = useTableMeta()

  const isSummary = plot.source === 'summary'

  const runIds = useMemo(
    () => plotRunIds(allRuns, { proposal, selection: plot.runs }),
    [plot.runs, allRuns, proposal]
  )

  const runNumbers = useMemo(() => runIds.map((run) => run.run), [runIds])
  const previewRuns = runNumbers.slice(0, PREVIEW_RUN_LIMIT)
  const leftOut = isSummary ? 0 : runNumbers.length - previewRuns.length

  const { data: summaryData, computedAt: summaryComputedAt } =
    useSummaryPlotData({
      runIds,
      variables: plot.variables,
      enabled: isSummary,
    })
  const {
    data: previewData,
    status,
    chunks,
    markChunkFailed,
    retryFailedChunks,
    singleRun,
    computedAt: previewComputedAt,
    outdated,
    reload,
    reloading,
  } = usePreviewPlotData({
    runs: previewRuns,
    variable: plot.variables[0],
    enabled: !isSummary,
  })

  const data = summaryData ?? previewData
  const { traces, meta } = data
  const computedAt = summaryComputedAt ?? previewComputedAt
  const waiting = useGrowPopup(data, popupFrame)

  // A retry keeps the failed alert up until its data draws or fails again, so
  // the view does not flicker and Try again keeps its focus.
  const [showsFailed, setShowsFailed] = useState(false)
  if (status === 'failed' && !showsFailed) {
    setShowsFailed(true)
  }
  if (status === 'ready' && showsFailed) {
    setShowsFailed(false)
  }
  const retrying = showsFailed && status === 'loading'

  return (
    <Stack align="flex-start" justify="flex-start">
      {chunks.map(({ key, runs }) => (
        <PreviewChunkLoader
          key={key}
          proposal={proposal}
          runs={runs}
          variable={plot.variables[0]}
          onFailed={markChunkFailed}
        />
      ))}
      {!traces.length && showsFailed ? (
        <FailedPlotAlert retrying={retrying} onRetry={retryFailedChunks} />
      ) : (!traces.length && status === 'loading') || waiting ? (
        <Skeleton className={cx(classes.frame, classes.wide)} radius="xl" />
      ) : !traces.length ? (
        <UnableToDisplayAlert title="Unable to display the plot">
          <Text size="sm">
            {leftOut > 0
              ? `None of the first ${PREVIEW_RUN_LIMIT} runs has data that can be plotted.`
              : 'None of its runs has data that can be plotted.'}
          </Text>
        </UnableToDisplayAlert>
      ) : meta.type === 'image' ? (
        <Image
          src={traces[0].data?.value}
          className={classes.figure}
          style={meta.shape && figureVars(meta.shape)}
          fit="contain"
        />
      ) : meta.type === 'scalar' ? (
        <UnableToDisplayAlert title="Unable to display the plot">
          <Text size="sm">
            {"The plot can't be displayed because the value is a scalar "}
            <Code>{traces[0].data?.value as string}</Code>.
          </Text>
        </UnableToDisplayAlert>
      ) : meta.type === 'unsupported' ? (
        <UnableToDisplayAlert title="Unable to display the plot">
          <Text size="sm">
            {"The plot can't be displayed because the value is unsupported."}
          </Text>
        </UnableToDisplayAlert>
      ) : (
        <Plot traces={traces} meta={meta} />
      )}
      <ViewStatus>
        {singleRun && <SingleRunItem {...singleRun} />}
        {leftOut > 0 && <RunLimitItem total={runNumbers.length} />}
        {computedAt !== null && (
          <ComputedItem
            time={computedAt}
            outdated={outdated}
            onReload={() => void reload()}
            reloading={reloading}
          />
        )}
      </ViewStatus>
    </Stack>
  )
}

export default PlotContainer
