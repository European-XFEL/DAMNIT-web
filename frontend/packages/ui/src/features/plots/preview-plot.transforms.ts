import { partition } from 'lodash-es'

import type { RunId } from '#src/data/table/table-data.types'
import { MAX_ATTEMPTS } from '#src/features/plots/utils/preview-runs'
import { formatList, formatRun, formatRunRange } from '#src/utils/format'

import type { SingleRunKind } from './plots.types'
import { PREVIEW_RUN_LIMIT } from './plots.constants'

// "Runs 3 to 5, 9 and p900485 · run 1": the open proposal's runs as ranges, then
// each guest proposal's run by name.
function listRuns(runs: RunId[], openProposal: string) {
  const [own, guests] = partition(
    runs,
    ({ proposal }) => proposal === openProposal
  )

  const ranges: { first: number; last: number }[] = []
  for (const { run } of own) {
    const previous = ranges.at(-1)
    if (previous && run === previous.last + 1) {
      previous.last = run
      continue
    }

    ranges.push({ first: run, last: run })
  }

  const names = formatList([
    ...ranges.map(formatRunRange),
    ...guests.map((run) => formatRun(run, openProposal)),
  ])
  if (own.length === 0) {
    return names
  }

  return `${own.length === 1 ? 'Run' : 'Runs'} ${names}`
}

export function describeOutdatedRuns(runs: RunId[], openProposal: string) {
  const verb = runs.length === 1 ? 'has' : 'have'

  return `${listRuns(runs, openProposal)} ${verb} newer data.`
}

export function describeFailedRuns(runs: RunId[], openProposal: string) {
  const list = listRuns(runs, openProposal)

  return `${list} failed to load, after ${MAX_ATTEMPTS} tries.`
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
