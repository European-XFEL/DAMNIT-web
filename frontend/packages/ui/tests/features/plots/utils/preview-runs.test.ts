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
function requested(fields: PreviewFields, runs: string[]): RunsState {
  return requestRuns(EMPTY_RUNS, {
    wanted: { meta: [], data: [], [fields]: runs },
    seen: new Map(),
    newest: new Map(),
  })
}

test('a run with a preview is loaded, one with a null preview failed, and one with no cell or left out is missing', () => {
  const settled = settledRuns(['6996:1', '6996:2', '6996:3', '6996:4'], {
    runs: [
      { proposal: '6996', run: 1, cells: [cellOf(spectrum)] },
      { proposal: '6996', run: 2, cells: [cellOf(null)] },
      { proposal: '6996', run: 3, cells: [] },
    ],
  })

  expect(settled).toEqual({
    loaded: ['6996:1'],
    failed: ['6996:2'],
    missing: ['6996:3', '6996:4'],
  })
})

test('a request whose runs field failed, with null data, fails every run it asked for', () => {
  expect(settledRuns(['6996:1', '6996:2'], null)).toEqual({
    loaded: [],
    failed: ['6996:1', '6996:2'],
    missing: [],
  })
})

test('metadata goes in one request, and data in requests of 50 runs', () => {
  const runs = times(120, (index) => `6996:${index + 1}`)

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
  const { requests } = requestRuns(requested('meta', ['6996:1', '6996:2']), {
    wanted: { meta: ['6996:1', '6996:2', '6996:3'], data: ['6996:2'] },
    seen: new Map(),
    newest: new Map(),
  })

  expect(requests.map(({ fields, runs }) => ({ fields, runs }))).toEqual([
    { fields: 'meta', runs: ['6996:1', '6996:2'] },
    { fields: 'meta', runs: ['6996:3'] },
  ])
})

test('a request takes a key no earlier request had, even once that one settled', () => {
  const settled = settleRequest(requested('meta', ['6996:1']), {
    key: 0,
    settled: { loaded: ['6996:1'], failed: [], missing: [] },
  })

  const { requests } = requestRuns(settled, {
    wanted: { meta: [], data: ['6996:1'] },
    seen: new Map(),
    newest: new Map(),
  })

  expect(requests.map(({ key }) => key)).toEqual([1])
})

test('a settled run keeps its newest read, and a failed one keeps the read before', () => {
  const state: RunsState = {
    ...requested('data', ['6996:1', '6996:2', '6996:3']),
    lastRead: new Map([
      ['6996:1', 'missing'],
      ['6996:2', 'loaded'],
      ['6996:3', 'loaded'],
    ]),
  }

  const { lastRead } = settleRequest(state, {
    key: 0,
    settled: { loaded: ['6996:1'], failed: ['6996:3'], missing: ['6996:2'] },
  })

  expect(lastRead).toEqual(
    new Map([
      ['6996:1', 'loaded'],
      ['6996:2', 'missing'],
      ['6996:3', 'loaded'],
    ])
  )
})

test('an answer to a request that is gone changes nothing', () => {
  const state = requested('meta', ['6996:1'])

  const next = settleRequest(state, {
    key: 7,
    settled: { loaded: ['6996:1'], failed: [], missing: [] },
  })

  expect(next).toBe(state)
})

test('Reload asks at once for a run whose tries ran out, with 3 more', () => {
  const state: RunsState = {
    ...EMPTY_RUNS,
    attempts: new Map([['6996:2', 3]]),
    waiting: new Set(['6996:2']),
  }

  const { attempts, waiting, reloads } = reloadRuns(state, ['6996:2'])

  expect({ attempts, waiting, reloads }).toEqual({
    attempts: new Map(),
    waiting: new Set(),
    reloads: new Set(['6996:2']),
  })
})

test('the outdated runs are the displayed ones whose cell moved past the time of their data, in run order', () => {
  type DisplayedOptions = { computedAt: number | null }
  const displayed = (run: string, { computedAt }: DisplayedOptions) => ({
    run,
    preview: { ...spectrum, computed_at: computedAt },
  })

  const outdated = outdatedRuns({
    displayed: [
      displayed('6996:1', { computedAt: 100 }),
      displayed('6996:2', { computedAt: 100 }),
      displayed('6996:3', { computedAt: 100 }),
      displayed('6996:4', { computedAt: null }),
    ],
    computedAtOf: new Map([
      ['6996:1', 200],
      ['6996:2', 100],
      ['6996:4', 300],
    ]),
  })

  // Run 3 has no cell time and run 4's data no time
  expect(outdated).toEqual(['6996:1'])
})

test('a plot with nothing to draw gives too large over unsupported over missing', () => {
  expect(unavailableReason(['missing', 'too_large', 'unsupported'])).toBe(
    'too_large'
  )
  expect(unavailableReason(['missing', 'unsupported'])).toBe('unsupported')
  expect(unavailableReason(['missing'])).toBe('missing')
})
