import { expect, test } from 'vitest'

import {
  describeFailedRuns,
  describeHiddenRuns,
  describeLeftOutRuns,
  describeOutdatedRuns,
} from '#src/features/plots/preview-plot.transforms'

const OPEN = '6996'
const GUEST_RUN = { proposal: '900485', run: 1 }

const own = (runs: number[]) => runs.map((run) => ({ proposal: OPEN, run }))

test('several runs that failed to load are named together', () => {
  expect(describeFailedRuns(own([3, 4, 5, 9]), OPEN)).toBe(
    'Runs 3 to 5 and 9 failed to load, after 3 tries.'
  )
})

test('one outdated run is named alone', () => {
  expect(describeOutdatedRuns(own([2]), OPEN)).toBe('Run 2 has newer data.')
})

test('several outdated runs are joined with no comma before the "and"', () => {
  expect(describeOutdatedRuns(own([2, 5, 9]), OPEN)).toBe(
    'Runs 2, 5 and 9 have newer data.'
  )
})

test('outdated runs in a row are named as a range', () => {
  expect(describeOutdatedRuns(own([1, 2, 3, 5, 9]), OPEN)).toBe(
    'Runs 1 to 3, 5 and 9 have newer data.'
  )
})

test("a guest proposal's run is named with its proposal, after the open proposal's runs", () => {
  expect(describeOutdatedRuns([...own([2]), GUEST_RUN], OPEN)).toBe(
    'Run 2 and p900485 · run 1 have newer data.'
  )
})

test("a guest proposal's run alone is named with no run noun before it", () => {
  expect(describeFailedRuns([GUEST_RUN], OPEN)).toBe(
    'p900485 · run 1 failed to load, after 3 tries.'
  )
})

test('a heatmap over several runs says heatmaps show one run', () => {
  expect(describeHiddenRuns({ kind: 'heatmap', hiddenCount: 2 })).toBe(
    'Heatmaps show one run at a time. 2 other runs with data are not shown.'
  )
})

test('one run left out is named in the singular', () => {
  expect(describeHiddenRuns({ kind: 'image', hiddenCount: 1 })).toBe(
    'Images show one run at a time. 1 other run with data is not shown.'
  )
})

test('a preview over 300 runs says the other 250 are not shown', () => {
  expect(describeLeftOutRuns(250)).toBe(
    'A preview reads at most 50 runs. The other 250 runs are not shown.'
  )
})

test('a preview over 51 runs names the one left out in the singular', () => {
  expect(describeLeftOutRuns(1)).toBe(
    'A preview reads at most 50 runs. The other run is not shown.'
  )
})
