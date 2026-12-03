import { chunk, difference, partition } from 'lodash-es'

import type { PreviewRunsResult } from '#src/features/plots/preview-plot.graphql'
import type { PreviewReason } from '#src/features/plots/preview-plot.types'

// Each data request reads its runs one after another in the API's pool, so a
// plot over many runs draws as each request lands.
const DATA_REQUEST_SIZE = 50

export type PreviewFields = 'meta' | 'data'

type PreviewRequest = {
  key: number
  fields: PreviewFields
  runs: number[]
  // Each run's cached cell `computed_at` when asked, for the runs with a cell.
  seen: ReadonlyMap<number, number | null>
}

export type RunsState = {
  requests: readonly PreviewRequest[]
  // Never starts over, so no two requests share a key.
  nextKey: number
  // Runs a request is done with, which the cache may not have broadcast yet.
  done: Record<PreviewFields, ReadonlySet<number>>
  // Runs that came back with no cell, which the cache cannot hold.
  missing: ReadonlySet<number>
  failed: ReadonlySet<number>
}

export const EMPTY_RUNS: RunsState = {
  requests: [],
  nextKey: 0,
  done: { meta: new Set(), data: new Set() },
  missing: new Set(),
  failed: new Set(),
}

export type Settled = {
  loaded: number[]
  failed: number[]
  missing: number[]
}

const add = (set: ReadonlySet<number>, runs: number[]) =>
  new Set([...set, ...runs])
const remove = (set: ReadonlySet<number>, runs: number[]) =>
  new Set(difference([...set], runs))

// A run that comes back with no cell, or is left out, has no such variable, so
// it settles as missing.
export function settledRuns(
  runs: number[],
  // Null when the root field failed, such as on a refused proposal
  data: PreviewRunsResult | null | undefined
): Settled {
  if (data == null) {
    return { loaded: [], failed: runs, missing: [] }
  }

  const cellOf = new Map(data.runs.map((run) => [run.run, run.cells[0]]))
  const [missing, found] = partition(
    runs,
    (run) => cellOf.get(run) === undefined
  )
  const [failed, loaded] = partition(
    found,
    (run) => cellOf.get(run)?.preview == null
  )

  return { loaded, failed, missing }
}

// Metadata goes in one request, and data in several.
export function requestRuns(
  state: RunsState,
  {
    wanted,
    seen,
  }: {
    wanted: Record<PreviewFields, number[]>
    seen: PreviewRequest['seen']
  }
): RunsState {
  const batches = [
    ...(wanted.meta.length
      ? [{ fields: 'meta' as const, runs: wanted.meta }]
      : []),
    ...chunk(wanted.data, DATA_REQUEST_SIZE).map((runs) => ({
      fields: 'data' as const,
      runs,
    })),
  ]

  return {
    ...state,
    requests: [
      ...state.requests,
      ...batches.map((batch, index) => ({
        key: state.nextKey + index,
        ...batch,
        seen,
      })),
    ],
    nextKey: state.nextKey + batches.length,
  }
}

type NextDoneOptions = {
  fields: PreviewFields
  settled: Settled
}

// A missing run gets its metadata again once its cell is back, and its data
// again once it has metadata. Until then its data counts as done: the cache
// may still show the stale cell.
function nextDone(
  { meta, data }: RunsState['done'],
  { fields, settled }: NextDoneOptions
): RunsState['done'] {
  const { loaded, missing } = settled

  return fields === 'meta'
    ? {
        meta: add(remove(meta, missing), loaded),
        data: remove(data, loaded),
      }
    : {
        meta: remove(meta, missing),
        data: add(data, [...loaded, ...missing]),
      }
}

type SettleRequestOptions = {
  key: number
  settled: Settled
}

export function settleRequest(
  state: RunsState,
  { key, settled }: SettleRequestOptions
): RunsState {
  const request = state.requests.find((request) => request.key === key)
  if (!request) {
    return state
  }

  return {
    ...state,
    requests: state.requests.filter((other) => other !== request),
    done: nextDone(state.done, { fields: request.fields, settled }),
    missing: add(remove(state.missing, settled.loaded), settled.missing),
    failed: add(state.failed, settled.failed),
  }
}

// The reason a plot with nothing to draw gives, the most telling one first: a
// variable too large in one run is too large in the others.
export function unavailableReason(
  reasons: PreviewReason[]
): PreviewReason | null {
  const order: PreviewReason[] = ['too_large', 'unsupported', 'missing']

  return order.find((reason) => reasons.includes(reason)) ?? null
}
