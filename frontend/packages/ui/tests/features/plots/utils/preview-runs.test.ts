import { times } from 'lodash-es'
import { expect, test } from 'vitest'

import type { PreviewCell } from '#src/features/plots/preview-plot.graphql'
import type { PreviewData } from '#src/features/plots/preview-plot.types'
import {
  EMPTY_RUNS,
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
  return requestRuns(EMPTY_RUNS, { meta: [], data: [], [fields]: runs })
}

test('a run with a preview is answered, one with a null preview failed, and one with no cell or left out is missing', () => {
  const settled = settledRuns([1, 2, 3, 4], {
    runs: [
      { run: 1, cells: [cellOf(spectrum)] },
      { run: 2, cells: [cellOf(null)] },
      { run: 3, cells: [] },
    ],
  })

  expect(settled).toEqual({ answered: [1], failed: [2], missing: [3, 4] })
})

test('a request whose runs field failed, with null data, fails every run it asked for', () => {
  expect(settledRuns([1, 2], null)).toEqual({
    answered: [],
    failed: [1, 2],
    missing: [],
  })
})

test('metadata goes in one request, and data in requests of 50 runs', () => {
  const runs = times(120, (index) => index + 1)

  const { requests } = requestRuns(EMPTY_RUNS, { meta: runs, data: runs })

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

test('a request takes a key no earlier request had, even once that one settled', () => {
  const settled = settleRequest(requested('meta', [1]), {
    key: 0,
    settled: { answered: [1], failed: [], missing: [] },
  })

  const { requests } = requestRuns(settled, { meta: [], data: [1] })

  expect(requests.map(({ key }) => key)).toEqual([1])
})

test('a run whose metadata is read again loads its data again', () => {
  const state: RunsState = {
    ...requested('meta', [1]),
    answered: { meta: new Set(), data: new Set([1, 2]) },
  }

  const { answered } = settleRequest(state, {
    key: 0,
    settled: { answered: [1], failed: [], missing: [] },
  })

  expect(answered).toEqual({ meta: new Set([1]), data: new Set([2]) })
})

test('a run gone by its data request is asked for its metadata again, and for its data only once it has metadata', () => {
  const state: RunsState = {
    ...requested('data', [1]),
    answered: { meta: new Set([1]), data: new Set() },
  }

  const { answered, missing } = settleRequest(state, {
    key: 0,
    settled: { answered: [], failed: [], missing: [1] },
  })

  expect(answered).toEqual({ meta: new Set(), data: new Set([1]) })
  expect(missing).toEqual(new Set([1]))
})

test('a missing run that is answered is missing no more', () => {
  const state: RunsState = {
    ...requested('meta', [1, 2]),
    missing: new Set([1, 2]),
  }

  const { missing } = settleRequest(state, {
    key: 0,
    settled: { answered: [1], failed: [], missing: [2] },
  })

  expect(missing).toEqual(new Set([2]))
})

test('an answer to a request that is gone changes nothing', () => {
  const state = requested('meta', [1])

  const next = settleRequest(state, {
    key: 7,
    settled: { answered: [1], failed: [], missing: [] },
  })

  expect(next).toBe(state)
})

test('a plot with nothing to draw gives too large over unsupported over missing', () => {
  expect(unavailableReason(['missing', 'too_large', 'unsupported'])).toBe(
    'too_large'
  )
  expect(unavailableReason(['missing', 'unsupported'])).toBe('unsupported')
  expect(unavailableReason(['missing'])).toBe('missing')
})
