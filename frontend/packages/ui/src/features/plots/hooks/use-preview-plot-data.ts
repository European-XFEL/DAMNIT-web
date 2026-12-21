import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react'
import { useApolloClient, useReactiveVar } from '@apollo/client/react'
import { useDidUpdate } from '@mantine/hooks'
import { max, min, partition } from 'lodash-es'

import { cellId } from '@damnit-frontend/shared/constants'
import { useAppSelector } from '#src/app/store/hooks'
import { parseRunKey, runKey } from '#src/data/table/table-data.transforms'
import type { RunId } from '#src/data/table/table-data.types'
import { reconnectCount, retryDelay } from '#src/graphql/live-updates'
import { formatRun } from '#src/utils/format'
import type { PlotData, SingleRunKind } from '#src/features/plots/plots.types'
import {
  CACHED_PREVIEWS_QUERY,
  PREVIEW_CELL_TIMES,
  writeNewestCellTimes,
  type PreviewCell,
} from '#src/features/plots/preview-plot.graphql'
import type {
  CellPreview,
  PreviewData,
} from '#src/features/plots/preview-plot.types'
import {
  canTry,
  EMPTY_RUNS,
  outdatedRuns,
  reloadRuns,
  requestRuns,
  resetAttempts,
  retryWaiting,
  settleRequest,
  unavailableReason,
  type PreviewRequest,
  type Settled,
} from '#src/features/plots/utils/preview-runs'
import { readPreviews } from '#src/features/plots/utils/read-previews'
import {
  toPlotMeta,
  toPlotTrace,
} from '#src/features/plots/utils/preview-traces'

type UsePreviewPlotDataOptions = {
  runs: RunId[]
  variable: string
  enabled: boolean
}

type PreviewStatusOptions = {
  loading: boolean
  failed: boolean
}

function previewStatus({ loading, failed }: PreviewStatusOptions) {
  if (loading) {
    return 'loading'
  }

  return failed ? 'failed' : 'ready'
}

const NO_DATA: PlotData = { traces: [], meta: { type: 'unsupported' } }
const MISSING: CellPreview = {
  __typename: 'PreviewUnavailable',
  reason: 'missing',
  detail: null,
}

const hasData = (preview: PreviewData) => 'data' in preview

// Read in render, and re-rendered by the cache's own broadcast. A useQuery
// watch reports a write a task late, after the request that wrote it settled.
function useCachedCells(ids: string[]) {
  const { cache } = useApolloClient()
  const idsKey = ids.join(',')
  const subscribe = useCallback(
    (onChange: () => void) =>
      idsKey
        ? cache.watch({
            query: CACHED_PREVIEWS_QUERY,
            variables: { ids: idsKey.split(',') },
            optimistic: true,
            returnPartialData: true,
            callback: onChange,
          })
        : () => {},
    [cache, idsKey]
  )

  // The cache hands back the same result until a watched cell changes
  return useSyncExternalStore(subscribe, () =>
    ids.length
      ? cache.diff<{ cachedCells: PreviewCell[] }>({
          query: CACHED_PREVIEWS_QUERY,
          variables: { ids },
          optimistic: true,
          returnPartialData: true,
        }).result
      : undefined
  )
}

export function usePreviewPlotData({
  runs: plotRuns,
  variable,
  enabled,
}: UsePreviewPlotDataOptions) {
  const proposal = useAppSelector((state) => state.metadata.proposal.value)
  const client = useApolloClient()

  const skip = !enabled || !proposal || !plotRuns.length
  // A summary plot passes every run of the proposal and needs none of this
  const runs = skip ? [] : plotRuns.map(runKey)

  // A guest proposal's run sits in the open proposal's database
  const idOf = (run: string) =>
    cellId({ database: proposal, ...parseRunKey(run), name: variable })
  const runOf = new Map(runs.map((run) => [idOf(run), run]))
  const cached = useCachedCells([...runOf.keys()])

  const [runsState, update] = useState(EMPTY_RUNS)
  const { requests, lastRead, attempts, waiting, ticks, reloads } = runsState

  // The run's preview as the cache holds it, missing while a request found no
  // cell and none has come since, and left out while unknown.
  const previewOf = new Map<string, CellPreview>()
  const seen = new Map<string, number | null>()
  // A table page read before a push can land after it and roll the cell's time
  // back. So the cell also keeps the newest time seen, for the next plot too.
  const newest = new Map<string, number>()
  const unkept = new Map<string, number>()
  for (const cell of cached?.cachedCells ?? []) {
    const run = runOf.get(cell.id)
    if (run === undefined) {
      continue
    }

    const time = cell.computed_at ?? null
    const kept = cell.newest_computed_at ?? null
    seen.set(run, time)
    const newestTime = max([time, kept])
    if (newestTime != null) {
      newest.set(run, newestTime)
      if (newestTime !== kept) {
        unkept.set(cell.id, newestTime)
      }
    }
    if (cell.preview) {
      previewOf.set(run, cell.preview)
    }
  }
  for (const [run, read] of lastRead) {
    if (read === 'missing' && !seen.has(run)) {
      previewOf.set(run, MISSING)
    }
  }

  useEffect(() => {
    if (unkept.size) {
      writeNewestCellTimes(client.cache, unkept)
    }
  })

  const withData = runs.flatMap((run) => {
    const preview = previewOf.get(run)
    return preview?.__typename === 'PreviewData' ? [{ run, preview }] : []
  })
  const isLine = withData[0]?.preview.dtype === 'array1d'
  const toDisplay = isLine ? withData : withData.slice(0, 1)
  const [displayed, unloaded] = partition(toDisplay, ({ preview }) =>
    hasData(preview)
  )

  const requested = new Set(requests.flatMap((request) => request.runs))
  const canAsk = (run: string) =>
    !requested.has(run) && !waiting.has(run) && canTry(attempts, run)
  const withoutMeta = runs.filter((run) => !previewOf.has(run))

  // DAMNIT may have computed a run again since the cache took its reason. So a
  // plot asks once more as it opens, showing the old reason meanwhile.
  const rechecking = new Set(
    runs.filter(
      (run) =>
        seen.has(run) &&
        previewOf.get(run)?.__typename === 'PreviewUnavailable' &&
        lastRead.get(run) !== 'loaded'
    )
  )
  const wanted = {
    meta: runs.filter(
      (run) => (!previewOf.has(run) || rechecking.has(run)) && canAsk(run)
    ),
    data: toDisplay
      .filter(({ run, preview }) => reloads.has(run) || !hasData(preview))
      .map(({ run }) => run)
      .filter(canAsk),
  }

  const wantedKey = `${wanted.meta.join(',')}|${wanted.data.join(',')}`
  useEffect(() => {
    if (wanted.meta.length || wanted.data.length) {
      update((state) => requestRuns(state, { wanted, seen, newest }))
    }
    // Once per set of wanted runs: `wanted`, `seen` and `newest` are new every
    // render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantedKey])

  const settle = (request: PreviewRequest, settled: Settled) => {
    // A run answered with no cell has none on the server, so the cell the cache
    // held when asked is stale. A cell pushed since is newer, and is asked again,
    // even once a late table page rolls its time back.
    const pushed = new Set<string>()
    client.cache.batch({
      update: (cache) => {
        for (const run of settled.missing) {
          const id = cache.identify({ __typename: 'Cell', id: idOf(run) })
          const cell = cache.readFragment<
            Pick<PreviewCell, 'computed_at' | 'newest_computed_at'>
          >({
            id,
            fragment: PREVIEW_CELL_TIMES,
            // A meta request's cell has no time, and is still the one asked
            returnPartialData: true,
          })
          const time = cell?.computed_at ?? null
          const newer =
            (max([time, cell?.newest_computed_at]) ?? -Infinity) >
            (request.newest.get(run) ?? -Infinity)
          if (cell && request.seen.get(run) === time && !newer) {
            cache.evict({ id })
          } else if (time !== null) {
            pushed.add(run)
          }
        }
      },
    })

    const missing = settled.missing.filter((run) => !pushed.has(run))
    update((state) =>
      settleRequest(state, {
        key: request.key,
        settled: { ...settled, missing },
      })
    )
  }

  // Each request goes out once. One still out when the plot closes is aborted,
  // which frees the queue.
  const sent = useRef(new Map<number, AbortController>())
  useEffect(() => {
    for (const request of requests) {
      if (sent.current.has(request.key)) {
        continue
      }

      const controller = new AbortController()
      sent.current.set(request.key, controller)
      void readPreviews(client, {
        proposal,
        fields: request.fields,
        runs: request.runs,
        variable,
        signal: controller.signal,
      }).then((settled) => {
        if (settled) {
          sent.current.delete(request.key)
          settle(request, settled)
        }
      })
    }
    // `settle` is new every render, and its request's render holds the right one
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requests])

  useEffect(() => {
    const controllers = sent.current
    return () => {
      for (const controller of controllers.values()) {
        controller.abort()
      }
      controllers.clear()
    }
  }, [])

  // A failed run tries again on the live-updates clock, up to 3 times in all.
  // The wait follows the run's own tries, so a run that fails late starts short.
  const triesSoFar = min([...waiting].map((run) => attempts.get(run) ?? 1))
  useEffect(() => {
    if (triesSoFar === undefined) {
      return
    }

    const timer = setTimeout(
      () => update(retryWaiting),
      retryDelay(triesSoFar - 1)
    )

    return () => clearTimeout(timer)
  }, [triesSoFar, ticks])

  const retryFailed = () => update(resetAttempts)

  const reconnects = useReactiveVar(reconnectCount)
  useDidUpdate(retryFailed, [reconnects])

  // The runs out of tries that the plot needs, for their metadata or data.
  const needed = new Set([...withoutMeta, ...unloaded.map(({ run }) => run)])
  const failedRuns = runs.filter(
    (run) => needed.has(run) && !canTry(attempts, run)
  )

  const loading =
    requests.some(({ runs }) => runs.some((run) => !rechecking.has(run))) ||
    wanted.data.length > 0 ||
    runs.some((run) => waiting.has(run) && !rechecking.has(run)) ||
    withoutMeta.some((run) => canTry(attempts, run))
  const status = previewStatus({
    loading,
    failed: failedRuns.length > 0 && !displayed.length,
  })

  // Why a plot with no run to draw has nothing, once every run is known.
  const reasons = runs.flatMap((run) => {
    const preview = previewOf.get(run)
    return preview?.__typename === 'PreviewUnavailable' ? [preview.reason] : []
  })
  const unavailable =
    reasons.length === runs.length ? unavailableReason(reasons) : null

  const computedAt =
    max(displayed.flatMap(({ preview }) => preview.computed_at ?? [])) ?? null
  const outdated = outdatedRuns({ displayed, computedAtOf: newest })

  // A reload that fails tries again on the retry clock, keeping the old trace.
  // A run no longer displayed is not asked again, so it ends its reload.
  const reload = () => update((state) => reloadRuns(state, outdated))
  const reloading = displayed.some(
    ({ run }) => reloads.has(run) && canTry(attempts, run)
  )

  // An image or a heatmap leaves out its other runs with data.
  const plotMeta = displayed.length ? toPlotMeta(displayed[0].preview) : null
  const hiddenCount = withData.length - toDisplay.length
  const kind: SingleRunKind | null =
    plotMeta?.type === 'image' || plotMeta?.type === 'heatmap'
      ? plotMeta.type
      : null
  const singleRun =
    kind && hiddenCount > 0
      ? { kind, run: parseRunKey(displayed[0].run), hiddenCount }
      : null

  const plotData = plotMeta
    ? {
        traces: displayed.map(({ run, preview }) => {
          const id = parseRunKey(run)
          return {
            ...toPlotTrace(preview, { name: formatRun(id, proposal) }),
            id: `${id.proposal}-${id.run}`,
          }
        }),
        meta: plotMeta,
      }
    : NO_DATA

  return {
    data: plotData,
    status,
    unavailable,
    failedRuns: failedRuns.map(parseRunKey),
    retryFailed,
    singleRun,
    computedAt,
    outdated: outdated.map(parseRunKey),
    reload,
    reloading,
  }
}
