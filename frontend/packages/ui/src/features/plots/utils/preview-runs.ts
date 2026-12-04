import { chunk, difference, partition } from 'lodash-es'

import type { PreviewRunsResult } from '#src/features/plots/preview-plot.graphql'
import type {
  PreviewData,
  PreviewReason,
} from '#src/features/plots/preview-plot.types'

// Each data request reads its runs one after another in the API's pool, so a
// plot over many runs draws as each request lands.
const DATA_REQUEST_SIZE = 50

const MAX_ATTEMPTS = 3

export type PreviewFields = 'meta' | 'data'

export type PreviewRequest = {
  key: number
  fields: PreviewFields
  runs: number[]
  // Each run's cached cell `computed_at` when asked, for the runs with a cell.
  seen: ReadonlyMap<number, number | null>
  // The plot's newest time per run when asked. Only a time past it is a push
  // that landed while the request was out.
  newest: ReadonlyMap<number, number>
}

export type RunsState = {
  requests: readonly PreviewRequest[]
  // Never starts over, so no two requests share a key.
  nextKey: number
  // Runs a request is done with, which the cache may not have broadcast yet.
  done: Record<PreviewFields, ReadonlySet<number>>
  // Runs that came back with no cell, which the cache cannot hold.
  missing: ReadonlySet<number>
  // Failed reads per run, counted until one answers.
  attempts: ReadonlyMap<number, number>
  // Runs that failed since the last retry, waiting for the retry clock.
  waiting: ReadonlySet<number>
  // How many times the retry clock fired since a request last answered every
  // run, which sets its next wait.
  retries: number
  // Displayed runs asked to reload, wanted despite their data until fresh data
  // answers or their tries run out.
  reloads: ReadonlySet<number>
}

export const EMPTY_RUNS: RunsState = {
  requests: [],
  nextKey: 0,
  done: { meta: new Set(), data: new Set() },
  missing: new Set(),
  attempts: new Map(),
  waiting: new Set(),
  retries: 0,
  reloads: new Set(),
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

type RequestRunsOptions = {
  wanted: Record<PreviewFields, number[]>
  seen: PreviewRequest['seen']
  newest: PreviewRequest['newest']
}

// Metadata goes in one request, data in several. A run an open request holds
// is left out, since StrictMode runs the asking effect twice.
export function requestRuns(
  state: RunsState,
  { wanted, seen, newest }: RequestRunsOptions
): RunsState {
  const open = new Set(state.requests.flatMap(({ runs }) => runs))
  const meta = wanted.meta.filter((run) => !open.has(run))
  const data = wanted.data.filter((run) => !open.has(run))
  const batches = [
    ...(meta.length ? [{ fields: 'meta' as const, runs: meta }] : []),
    ...chunk(data, DATA_REQUEST_SIZE).map((runs) => ({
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
        newest,
      })),
    ],
    nextKey: state.nextKey + batches.length,
  }
}

type NextDoneOptions = {
  fields: PreviewFields
  settled: Settled
}

// A missing run gets its metadata again once its cell is back, then its data.
// Until then its data counts as done, as the cache may show a stale cell.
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

// A run that answers starts its next request on a fresh count.
function nextAttempts(
  attempts: RunsState['attempts'],
  { loaded, failed, missing }: Settled
): RunsState['attempts'] {
  const next = new Map(attempts)
  for (const run of [...loaded, ...missing]) {
    next.delete(run)
  }
  for (const run of failed) {
    next.set(run, (next.get(run) ?? 0) + 1)
  }

  return next
}

export const canTry = ({ attempts }: RunsState, run: number) =>
  (attempts.get(run) ?? 0) < MAX_ATTEMPTS

// The retry clock fired, so the waiting runs are wanted again.
export function retryWaiting(state: RunsState): RunsState {
  return { ...state, waiting: new Set(), retries: state.retries + 1 }
}

// Try again and a reconnect ask every failed run now, off the retry clock.
export function resetAttempts(state: RunsState): RunsState {
  return { ...state, attempts: new Map(), waiting: new Set(), retries: 0 }
}

export function reloadRuns(state: RunsState, runs: number[]): RunsState {
  const attempts = new Map(state.attempts)
  for (const run of runs) {
    attempts.delete(run)
  }

  return {
    ...state,
    attempts,
    waiting: remove(state.waiting, runs),
    reloads: add(state.reloads, runs),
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

  const fresh = [...settled.loaded, ...settled.missing]

  return {
    ...state,
    requests: state.requests.filter((other) => other !== request),
    done: nextDone(state.done, { fields: request.fields, settled }),
    missing: add(remove(state.missing, settled.loaded), settled.missing),
    attempts: nextAttempts(state.attempts, settled),
    waiting: add(state.waiting, settled.failed),
    // The server answers again, so a later failure waits the shortest time
    retries: settled.failed.length ? state.retries : 0,
    reloads:
      request.fields === 'data' ? remove(state.reloads, fresh) : state.reloads,
  }
}

type OutdatedRunsOptions = {
  displayed: { run: number; preview: PreviewData }[]
  // The newest cell time seen per run, which a live push moves on.
  computedAtOf: ReadonlyMap<number, number>
}

export function outdatedRuns({
  displayed,
  computedAtOf,
}: OutdatedRunsOptions): number[] {
  return displayed.flatMap(({ run, preview }) => {
    const time = computedAtOf.get(run)
    const read = preview.computed_at

    return read != null && time != null && time > read ? [run] : []
  })
}

// The reason a plot with nothing to draw gives, the most telling first.
// A variable too large in one run is too large in the others.
export function unavailableReason(
  reasons: PreviewReason[]
): PreviewReason | null {
  const order: PreviewReason[] = ['too_large', 'unsupported', 'missing']

  return order.find((reason) => reasons.includes(reason)) ?? null
}
