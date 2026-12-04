import { times } from 'lodash-es'
import { expect, test } from 'vitest'

import type { PreviewCell } from '#src/features/plots/preview-plot.graphql'
import type { PreviewData } from '#src/features/plots/preview-plot.types'
import {
  EMPTY_RUNS,
  outdatedRuns,
  reloadRuns,
  requestRuns,
  settledRuns,
  settleRequest,
  unavailableReason,
  type PreviewFields,
  type RunsState,
} from '#src/features/plots/utils/preview-runs'

const spectrum: PreviewData = {
  __typename: 'PreviewData',
  dtype: 'array1d',
  name: 'spectrum',
  dims: ['pulse'],
  shape: [3],
}

function cellOf(preview: PreviewData | null): PreviewCell {
  return { id: 'spectrum', name: 'spectrum', preview }
}

// One request of `fields` for `runs`, which settles as request 0.
function requested(fields: PreviewFields, runs: number[]): RunsState {
  return requestRuns(EMPTY_RUNS, {
    wanted: { meta: [], data: [], [fields]: runs },
    seen: new Map(),
    newest: new Map(),
  })
}

test('a run with a preview is loaded, one with a null preview failed, and one with no cell or left out is missing', () => {
  const settled = settledRuns([1, 2, 3, 4], {
    runs: [
      { run: 1, cells: [cellOf(spectrum)] },
      { run: 2, cells: [cellOf(null)] },
      { run: 3, cells: [] },
    ],
  })

  expect(settled).toEqual({ loaded: [1], failed: [2], missing: [3, 4] })
})

test('a request whose runs field failed, with null data, fails every run it asked for', () => {
  expect(settledRuns([1, 2], null)).toEqual({
    loaded: [],
    failed: [1, 2],
    missing: [],
  })
})

test('metadata goes in one request, and data in requests of 50 runs', () => {
  const runs = times(120, (index) => index + 1)

  const { requests } = requestRuns(EMPTY_RUNS, {
    wanted: { meta: runs, data: runs },
    seen: new Map(),
    newest: new Map(),
  })

  expect(
    requests.map(({ key, fields, runs }) => ({
      key,
      fields,
      count: runs.length,
    }))
  ).toEqual([
    { key: 0, fields: 'meta', count: 120 },
    { key: 1, fields: 'data', count: 50 },
    { key: 2, fields: 'data', count: 50 },
    { key: 3, fields: 'data', count: 20 },
  ])
})

test('runs an open request holds are not asked again, as when an effect runs twice', () => {
  const { requests } = requestRuns(requested('meta', [1, 2]), {
    wanted: { meta: [1, 2, 3], data: [2] },
    seen: new Map(),
    newest: new Map(),
  })

  expect(requests.map(({ fields, runs }) => ({ fields, runs }))).toEqual([
    { fields: 'meta', runs: [1, 2] },
    { fields: 'meta', runs: [3] },
  ])
})

test('a request takes a key no earlier request had, even once that one settled', () => {
  const settled = settleRequest(requested('meta', [1]), {
    key: 0,
    settled: { loaded: [1], failed: [], missing: [] },
  })

  const { requests } = requestRuns(settled, {
    wanted: { meta: [], data: [1] },
    seen: new Map(),
    newest: new Map(),
  })

  expect(requests.map(({ key }) => key)).toEqual([1])
})

test('a run whose metadata is read again loads its data again', () => {
  const state: RunsState = {
    ...requested('meta', [1]),
    done: { meta: new Set(), data: new Set([1, 2]) },
  }

  const { done } = settleRequest(state, {
    key: 0,
    settled: { loaded: [1], failed: [], missing: [] },
  })

  expect(done).toEqual({ meta: new Set([1]), data: new Set([2]) })
})

test('a run gone by its data request is asked for its metadata again, and for its data only once it has metadata', () => {
  const state: RunsState = {
    ...requested('data', [1]),
    done: { meta: new Set([1]), data: new Set() },
  }

  const { done, missing } = settleRequest(state, {
    key: 0,
    settled: { loaded: [], failed: [], missing: [1] },
  })

  expect(done).toEqual({ meta: new Set(), data: new Set([1]) })
  expect(missing).toEqual(new Set([1]))
})

test('a missing run that loads is missing no more', () => {
  const state: RunsState = {
    ...requested('meta', [1, 2]),
    missing: new Set([1, 2]),
  }

  const { missing } = settleRequest(state, {
    key: 0,
    settled: { loaded: [1], failed: [], missing: [2] },
  })

  expect(missing).toEqual(new Set([2]))
})

test('a request that answers every run sets the retry clock back to its shortest wait', () => {
  const state: RunsState = { ...requested('data', [1, 2]), retries: 4 }

  const { retries } = settleRequest(state, {
    key: 0,
    settled: { loaded: [1], failed: [], missing: [2] },
  })

  expect(retries).toBe(0)
})

test('an answer to a request that is gone changes nothing', () => {
  const state = requested('meta', [1])

  const next = settleRequest(state, {
    key: 7,
    settled: { loaded: [1], failed: [], missing: [] },
  })

  expect(next).toBe(state)
})

test('Reload asks at once for a run whose tries ran out, with 3 more', () => {
  const state: RunsState = {
    ...EMPTY_RUNS,
    attempts: new Map([[2, 3]]),
    waiting: new Set([2]),
  }

  const { attempts, waiting, reloads } = reloadRuns(state, [2])

  expect({ attempts, waiting, reloads }).toEqual({
    attempts: new Map(),
    waiting: new Set(),
    reloads: new Set([2]),
  })
})

test('the outdated runs are the displayed ones whose cell moved past the time of their data, in run order', () => {
  type DisplayedOptions = { computedAt: number | null }
  const displayed = (run: number, { computedAt }: DisplayedOptions) => ({
    run,
    preview: { ...spectrum, computed_at: computedAt },
  })

  const outdated = outdatedRuns({
    displayed: [
      displayed(1, { computedAt: 100 }),
      displayed(2, { computedAt: 100 }),
      displayed(3, { computedAt: 100 }),
      displayed(4, { computedAt: null }),
    ],
    computedAtOf: new Map([
      [1, 200],
      [2, 100],
      [4, 300],
    ]),
  })

  // Run 3 has no cell time and run 4's data no time
  expect(outdated).toEqual([1])
})

test('a plot with nothing to draw gives too large over unsupported over missing', () => {
  expect(unavailableReason(['missing', 'too_large', 'unsupported'])).toBe(
    'too_large'
  )
  expect(unavailableReason(['missing', 'unsupported'])).toBe('unsupported')
  expect(unavailableReason(['missing'])).toBe('missing')
})
