import { expect, test } from 'vitest'

import {
  describeFailedRuns,
  describeHiddenRuns,
  describeLeftOutRuns,
  describeOutdatedRuns,
} from '#src/features/plots/preview-plot.transforms'

// The open proposal's runs
const own = (runs: number[]) => runs.map((run) => ({ proposal: '6996', run }))

test('several runs that failed to load are named together', () => {
  expect(describeFailedRuns(own([3, 4, 5, 9]))).toBe(
    'Runs 3 to 5 and 9 failed to load, after 3 tries.'
  )
})

test('one outdated run is named alone', () => {
  expect(describeOutdatedRuns(own([2]))).toBe('Run 2 has newer data.')
})

test('several outdated runs are joined with no comma before the "and"', () => {
  expect(describeOutdatedRuns(own([2, 5, 9]))).toBe(
    'Runs 2, 5 and 9 have newer data.'
  )
})

test('outdated runs in a row are named as a range', () => {
  expect(describeOutdatedRuns(own([1, 2, 3, 5, 9]))).toBe(
    'Runs 1 to 3, 5 and 9 have newer data.'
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
