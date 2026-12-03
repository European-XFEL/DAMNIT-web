import { chunk, partition } from 'lodash-es'

import type {
  PreviewRunsResult,
  PreviewRunsVariables,
} from '#src/features/plots/preview-plot.graphql'
import type { PreviewReason } from '#src/features/plots/preview-plot.types'

// Each data request reads its runs one after another in the API's pool, so a
// plot over many runs draws as each request lands.
const DATA_REQUEST_SIZE = 50

export type PreviewFields = 'meta' | 'data'

export type PreviewRequest = {
  key: number
  fields: PreviewFields
  runs: number[]
}

export type RunsState = {
  requests: readonly PreviewRequest[]
  // Never starts over, so no loader is reused for another request.
  nextKey: number
  // Runs a request answered, which the cache may not have broadcast yet.
  answered: Record<PreviewFields, ReadonlySet<number>>
  // Runs answered with no cell, which the cache cannot hold.
  missing: ReadonlySet<number>
  failed: ReadonlySet<number>
}

export const EMPTY_RUNS: RunsState = {
  requests: [],
  nextKey: 0,
  answered: { meta: new Set(), data: new Set() },
  missing: new Set(),
  failed: new Set(),
}

export type Settled = {
  answered: number[]
  failed: number[]
  missing: number[]
}

const add = (set: ReadonlySet<number>, runs: number[]) =>
  new Set([...set, ...runs])
const remove = (set: ReadonlySet<number>, runs: number[]) => {
  const removed = new Set(runs)

  return new Set([...set].filter((run) => !removed.has(run)))
}

// A run answered with no cell, or left out, has no such variable, so it settles
// as missing.
export function settledRuns(
  runs: number[],
  // Null when the root field failed, such as on a refused proposal
  data: PreviewRunsResult | null | undefined
): Settled {
  if (data == null) {
    return { answered: [], failed: runs, missing: [] }
  }

  const cellOf = new Map(data.runs.map((run) => [run.run, run.cells[0]]))
  const [missing, found] = partition(
    runs,
    (run) => cellOf.get(run) === undefined
  )
  const [failed, answered] = partition(
    found,
    (run) => cellOf.get(run)?.preview == null
  )

  return { answered, failed, missing }
}

// Metadata goes in one request, and data in several.
export function requestRuns(
  state: RunsState,
  wanted: Record<PreviewFields, number[]>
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
      })),
    ],
    nextKey: state.nextKey + batches.length,
  }
}

// A missing run gets its metadata again once its cell is back, and its data
// again once it has metadata. Until then its data counts as answered: the
// cache may still show the stale cell.
function nextAnswered(
  { meta, data }: RunsState['answered'],
  { fields, settled }: { fields: PreviewFields; settled: Settled }
): RunsState['answered'] {
  const { answered, missing } = settled

  return fields === 'meta'
    ? {
        meta: add(remove(meta, missing), answered),
        data: remove(data, answered),
      }
    : {
        meta: remove(meta, missing),
        data: add(data, [...answered, ...missing]),
      }
}

export function settleRequest(
  state: RunsState,
  { key, settled }: { key: number; settled: Settled }
): RunsState {
  const request = state.requests.find((request) => request.key === key)
  if (!request) {
    return state
  }

  return {
    ...state,
    requests: state.requests.filter((other) => other !== request),
    answered: nextAnswered(state.answered, { fields: request.fields, settled }),
    missing: add(remove(state.missing, settled.answered), settled.missing),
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

type PreviewRunsVariablesOptions = {
  proposal: string
  runs: number[]
  variable: string
}

export function previewRunsVariables({
  proposal,
  runs,
  variable,
}: PreviewRunsVariablesOptions): PreviewRunsVariables {
  return {
    proposal,
    ids: runs.map((run) => ({ proposal, run })),
    per_page: runs.length,
    variable,
  }
}
