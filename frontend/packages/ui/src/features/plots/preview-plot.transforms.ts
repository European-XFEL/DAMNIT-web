import type { RunId } from '#src/data/table/table-data.types'
import { MAX_ATTEMPTS } from '#src/features/plots/utils/preview-runs'
import { formatRunRanges } from '#src/utils/format'

import type { SingleRunKind } from './plots.types'
import { PREVIEW_RUN_LIMIT } from './plots.constants'

function listRuns(runs: RunId[]) {
  const ranges: { first: number; last: number }[] = []
  for (const { run } of runs) {
    const previous = ranges.at(-1)
    if (previous && run === previous.last + 1) {
      previous.last = run
      continue
    }

    ranges.push({ first: run, last: run })
  }

  return formatRunRanges(ranges)
}

export function describeOutdatedRuns(runs: RunId[]) {
  const [noun, verb] = runs.length === 1 ? ['Run', 'has'] : ['Runs', 'have']

  return `${noun} ${listRuns(runs)} ${verb} newer data.`
}

export function describeFailedRuns(runs: RunId[]) {
  const noun = runs.length === 1 ? 'Run' : 'Runs'

  return `${noun} ${listRuns(runs)} failed to load, after ${MAX_ATTEMPTS} tries.`
}

type DescribeHiddenRunsOptions = {
  kind: SingleRunKind
  hiddenCount: number
}

export function describeHiddenRuns({
  kind,
  hiddenCount,
}: DescribeHiddenRunsOptions) {
  const plural = kind === 'image' ? 'Images' : 'Heatmaps'
  const left =
    hiddenCount === 1
      ? '1 other run with data is not shown.'
      : `${hiddenCount} other runs with data are not shown.`

  return `${plural} show one run at a time. ${left}`
}

export function describeLeftOutRuns(leftOut: number) {
  const other =
    leftOut === 1
      ? 'The other run is not shown.'
      : `The other ${leftOut} runs are not shown.`

  return `A preview reads at most ${PREVIEW_RUN_LIMIT} runs. ${other}`
}
