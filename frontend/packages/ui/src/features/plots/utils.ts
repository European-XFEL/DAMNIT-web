import { sortBy, uniq } from 'lodash-es'

import { getTitleByName, runKey } from '#src/data/table/table-data.transforms'
import type { RunId, Variable } from '#src/data/table/table-data.types'
import type { PlotSpec } from '#src/types'

// "Pulses vs. Run" for a summary, "Detector image" for a preview. A variable
// with no title goes by its name.
export function plotName(
  { source, variables }: PlotSpec,
  variableMeta: Record<string, Variable>
) {
  const titleOf = (name: string) => getTitleByName(variableMeta, name)

  return source === 'summary'
    ? `${titleOf(variables[1])} vs. ${titleOf(variables[0])}`
    : titleOf(variables[0])
}

// A single run reads as a range of one, and a guest proposal's run or range
// takes its proposal before a colon.
const RUN_OR_RANGE = /^(?:(\d+)\s*:\s*)?(\d+)(?:\s*-\s*(\d+))?$/

// Wider than any proposal's runs, so a range or a selection past it is a typo
// like one zero too many, which would otherwise hang the tab building the list.
const MAX_RUNS = 10_000

// A plot's run is a token: `5` for the open proposal's run 5, and `900485:5`
// for a guest proposal's.
function readRunToken(token: string) {
  const [proposal, run] = token.includes(':')
    ? token.split(':')
    : [undefined, token]

  return { proposal, run: Number(run) }
}

// The open proposal's runs first, then each guest proposal's by number.
function sortRunTokens(tokens: Iterable<string>) {
  return sortBy(uniq([...tokens]), [
    (token) => Number(readRunToken(token).proposal ?? -1),
    (token) => readRunToken(token).run,
  ])
}

// Reads the dialog's run selection: a comma-separated list of runs and ranges,
// as the field's hint spells out ("3, 7, 10-20, 900485:5").
export function parseRunSelection(
  input: string
): { runs: string[] } | { error: string } {
  const runs = new Set<string>()

  for (const rawEntry of input.split(',')) {
    const entry = rawEntry.trim()
    if (entry === '') {
      continue
    }

    const match = RUN_OR_RANGE.exec(entry)
    if (match === null) {
      return { error: `"${entry}" is not a run or a range` }
    }

    const [, proposal, firstText, lastText = firstText] = match
    const first = Number(firstText)
    const last = Number(lastText)
    const bottom = Math.min(first, last)
    const top = Math.max(first, last)
    // Past the largest safe integer, `run++` stops counting and never ends.
    if (!Number.isSafeInteger(top)) {
      return { error: `"${entry}" is not a run or a range` }
    }
    if (top - bottom >= MAX_RUNS) {
      return { error: `"${entry}" spans more than ${MAX_RUNS} runs` }
    }

    for (let run = bottom; run <= top; run++) {
      runs.add(proposal === undefined ? String(run) : `${proposal}:${run}`)
    }
    if (runs.size > MAX_RUNS) {
      return { error: `The selection holds more than ${MAX_RUNS} runs` }
    }
  }

  if (runs.size === 0) {
    return { error: 'Enter at least one run' }
  }

  return { runs: sortRunTokens(runs) }
}

type RunRange = { proposal?: string; first: number; last: number }

// Writes runs in the form `parseRunSelection` reads, with each row of
// consecutive runs of one proposal as one range: 1-20,25,900485:1-3.
export function formatRunSelection(runs: string[]) {
  const ranges: RunRange[] = []

  for (const { proposal, run } of sortRunTokens(runs).map(readRunToken)) {
    const range = ranges.at(-1)
    if (
      range !== undefined &&
      range.proposal === proposal &&
      run === range.last + 1
    ) {
      range.last = run
    } else {
      ranges.push({ proposal, first: run, last: run })
    }
  }

  return ranges
    .map(({ proposal, first, last }) => {
      const span = first === last ? `${first}` : `${first}-${last}`
      return proposal === undefined ? span : `${proposal}:${span}`
    })
    .join(',')
}

type PlotRunIdsOptions = {
  proposal: string
  selection?: string[]
}

export function plotRunIds(
  allRuns: RunId[],
  { proposal, selection }: PlotRunIdsOptions
) {
  if (selection === undefined) {
    return allRuns
  }

  const wanted = new Set(
    selection.map((token) => {
      const { proposal: tokenProposal, run } = readRunToken(token)
      return runKey({ proposal: tokenProposal ?? proposal, run })
    })
  )

  return allRuns.filter((run) => wanted.has(runKey(run)))
}

const MARKER_SIZE = 6 // Plotly's default
// From this length on, Plotly's default draws a trace as a bare line.
const PLOTLY_POINTS_LINES_ONLY = 20

// A line draws a lone point as nothing, so a finite value whose neighbors are
// NaN or the array's end vanishes. A null result keeps Plotly's default look.
export function loneValueMarkerSizes(y: readonly (number | string)[]) {
  if (y.length < PLOTLY_POINTS_LINES_ONLY) {
    return null
  }

  const finiteAt = (index: number) => Number.isFinite(y[index])
  const sizes = y.map((_, index) =>
    finiteAt(index) && !finiteAt(index - 1) && !finiteAt(index + 1)
      ? MARKER_SIZE
      : 0
  )

  return sizes.includes(MARKER_SIZE) ? sizes : null
}
