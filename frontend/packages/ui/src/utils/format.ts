import dayjs from 'dayjs'
import { sortBy, uniq } from 'lodash-es'

export function formatDate(timestamp: number) {
  const formattedDate = dayjs(timestamp).format('DD MMMM YYYY')
  const formattedTime = dayjs(timestamp).format('HH:mm:ss')

  return `${formattedTime} | ${formattedDate}`
}

// No runs of its own means the plot follows every run, however many arrive.
export function formatRunsSubtitle(runs: string[] | undefined) {
  if (!runs) {
    return 'All runs'
  }

  const numbers = sortBy(uniq(runs.map(Number)))
  if (numbers.length === 0) {
    return ''
  }

  const first = numbers[0]
  const last = numbers[numbers.length - 1]
  if (numbers.length === 1) {
    return `Run ${first}`
  }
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

export function formatRunRanges(ranges: { first: number; last: number }[]) {
  return listFormat.format(
    ranges.map(({ first, last }) =>
      first === last ? String(first) : `${first} to ${last}`
    )
  )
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
