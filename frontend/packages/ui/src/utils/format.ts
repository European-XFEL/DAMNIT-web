import dayjs from 'dayjs'
import { sortBy, uniq } from 'lodash-es'

import { runIdOfToken } from './run-token'

export function formatDate(timestamp: number) {
  const formattedDate = dayjs(timestamp).format('DD MMMM YYYY')
  const formattedTime = dayjs(timestamp).format('HH:mm:ss')

  return `${formattedTime} | ${formattedDate}`
}

type Run = { proposal: string; run: number }

// "Run 5" for the open proposal's run, and "p900485 · run 5" for a guest's
export function formatRun({ proposal, run }: Run, openProposal: string) {
  return proposal === openProposal ? `Run ${run}` : `p${proposal} · run ${run}`
}

// No runs of its own means the plot follows every run, however many arrive.
export function formatRunsSubtitle(
  runs: string[] | undefined,
  openProposal: string
) {
  if (!runs) {
    return 'All runs'
  }

  const ids = uniq(runs).map((token) => runIdOfToken(token, openProposal))
  if (ids.length === 0) {
    return ''
  }
  if (ids.length === 1) {
    return formatRun(ids[0], openProposal)
  }

  const proposals = uniq(ids.map(({ proposal }) => proposal))
  if (proposals.some((proposal) => proposal !== openProposal)) {
    return proposals.length === 1
      ? `${formatRunCount(ids.length)} of p${proposals[0]}`
      : `${formatRunCount(ids.length)} of ${proposals.length} proposals`
  }

  const numbers = sortBy(ids.map(({ run }) => run))
  const first = numbers[0]
  const last = numbers[numbers.length - 1]
  if (last - first === numbers.length - 1) {
    return `Runs ${first}-${last}`
  }
  return `${numbers.length} runs, ${first}-${last}`
}

const numberFormat = new Intl.NumberFormat('en')

export function formatRunCount(count: number) {
  return `${numberFormat.format(count)} ${count === 1 ? 'run' : 'runs'}`
}

// "1 to 3, 5 and 9", with no comma before the "and"
const listFormat = new Intl.ListFormat('en-GB')

export function formatList(items: string[]) {
  return listFormat.format(items)
}

type RunRange = { first: number; last: number }

export function formatRunRange({ first, last }: RunRange) {
  return first === last ? String(first) : `${first} to ${last}`
}

export function formatRunRanges(ranges: RunRange[]) {
  return formatList(ranges.map(formatRunRange))
}

export function formatNumber(number: number, options = {}): number {
  return Number.isInteger(number) ? number : formatFloat(number, options)
}

function formatFloat(number: number, { offset = 2 } = {}) {
  const decimal = -1 * Math.floor(Math.log10(Math.abs(number)))
  return Number(number.toFixed(decimal >= 0 ? decimal + offset : 1))
}

export function formatUrl(url: string | undefined) {
  return (url || '/').replace(/\/?$/, '/')
}
