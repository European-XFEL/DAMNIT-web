import { chunk, difference, partition } from 'lodash-es'

import { runKey } from '#src/data/table/table-data.transforms'
import type { PreviewRunsResult } from '#src/features/plots/preview-plot.graphql'
import type {
  PreviewData,
  PreviewReason,
} from '#src/features/plots/preview-plot.types'

// Each data request reads its runs one after another in the API's pool, so a
// plot over many runs draws as each request lands.
const DATA_REQUEST_SIZE = 50

export const MAX_ATTEMPTS = 3

export type PreviewFields = 'meta' | 'data'

export type PreviewRequest = {
  key: number
  fields: PreviewFields
  runs: string[]
  // Each run's cached cell `computed_at` when asked, for the runs with a cell.
  seen: ReadonlyMap<string, number | null>
  // The plot's newest time per run when asked. Only a time past it is a push
  // that landed while the request was out.
  newest: ReadonlyMap<string, number>
}

// Each run goes by its `runKey`, so a guest proposal's run stays apart from the
// open proposal's run of the same number.
export type RunsState = {
  requests: readonly PreviewRequest[]
  // Never starts over, so no two requests share a key.
  nextKey: number
  // A loaded run had its cached reason asked again. A missing run came back
  // with no cell, which the cache cannot hold.
  lastRead: ReadonlyMap<string, 'loaded' | 'missing'>
  // Failed reads per run, counted until one answers.
  attempts: ReadonlyMap<string, number>
  // Runs that failed since the last retry and can try again, waiting for the
  // retry clock.
  waiting: ReadonlySet<string>
  // Each tick of the retry clock counts, so the clock starts again for a run
  // that failed in the same render as the tick.
  ticks: number
  // Displayed runs asked to reload, wanted despite their data until fresh data
  // answers or their tries run out.
  reloads: ReadonlySet<string>
}

export const EMPTY_RUNS: RunsState = {
  requests: [],
  nextKey: 0,
  lastRead: new Map(),
  attempts: new Map(),
  waiting: new Set(),
  ticks: 0,
  reloads: new Set(),
}

export type Settled = {
  loaded: string[]
  failed: string[]
  missing: string[]
}

const add = (set: ReadonlySet<string>, runs: string[]) =>
  new Set([...set, ...runs])
const remove = (set: ReadonlySet<string>, runs: string[]) =>
  new Set(difference([...set], runs))

// A run that comes back with no cell, or is left out, has no such variable, so
// it settles as missing.
export function settledRuns(
  runs: string[],
  // Null when the root field failed, such as on a refused proposal
  data: PreviewRunsResult | null | undefined
): Settled {
  if (data == null) {
    return { loaded: [], failed: runs, missing: [] }
  }

  const cellOf = new Map(data.runs.map((run) => [runKey(run), run.cells[0]]))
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
  wanted: Record<PreviewFields, string[]>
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

export const canTry = (attempts: RunsState['attempts'], run: string) =>
  (attempts.get(run) ?? 0) < MAX_ATTEMPTS

// The retry clock fired, so the waiting runs are wanted again.
export function retryWaiting(state: RunsState): RunsState {
  return { ...state, waiting: new Set(), ticks: state.ticks + 1 }
}

// Try again and a reconnect ask every failed run now, off the retry clock.
export function resetAttempts(state: RunsState): RunsState {
  return { ...state, attempts: new Map(), waiting: new Set() }
}

export function reloadRuns(state: RunsState, runs: string[]): RunsState {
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
  const attempts = nextAttempts(state.attempts, settled)

  return {
    ...state,
    requests: state.requests.filter((other) => other !== request),
    // A missing run's reason is asked again once its cell is back
    lastRead: new Map([
      ...state.lastRead,
      ...settled.loaded.map((run) => [run, 'loaded'] as const),
      ...settled.missing.map((run) => [run, 'missing'] as const),
    ]),
    attempts,
    waiting: add(
      state.waiting,
      settled.failed.filter((run) => canTry(attempts, run))
    ),
    reloads:
      request.fields === 'data' ? remove(state.reloads, fresh) : state.reloads,
  }
}

type OutdatedRunsOptions = {
  displayed: { run: string; preview: PreviewData }[]
  // The newest cell time seen per run, which a live push moves on.
  computedAtOf: ReadonlyMap<string, number>
}

export function outdatedRuns({
  displayed,
  computedAtOf,
}: OutdatedRunsOptions): string[] {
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
