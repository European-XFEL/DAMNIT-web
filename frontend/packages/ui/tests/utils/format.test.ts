import { describe, expect, test } from 'vitest'

import {
  formatDate,
  formatNumber,
  formatRunsSubtitle,
  formatUrl,
} from '#src/utils/format'

describe('formatNumber', () => {
  test('passes integers through unchanged', () => {
    expect(formatNumber(42)).toBe(42)
  })

  test('rounds a float to two decimals', () => {
    expect(formatNumber(3.14159)).toBe(3.14)
  })

  test('keeps more decimals for small magnitudes (adaptive precision)', () => {
    expect(formatNumber(0.001234)).toBe(0.00123)
  })
})

describe('formatDate', () => {
  test('formats as "HH:mm:ss | DD MMMM YYYY" in UTC', () => {
    const timestamp = Date.UTC(2023, 5, 9, 8, 5, 3)
    expect(formatDate(timestamp)).toBe('08:05:03 | 09 June 2023')
  })
})

describe('formatRunsSubtitle', () => {
  const OPEN = '6996'

  test('says all runs for a plot with no runs of its own', () => {
    expect(formatRunsSubtitle(undefined, OPEN)).toBe('All runs')
  })

  test('returns an empty string for an empty selection', () => {
    expect(formatRunsSubtitle([], OPEN)).toBe('')
  })

  test('shows a single run', () => {
    expect(formatRunsSubtitle(['5'], OPEN)).toBe('Run 5')
  })

  test('shows a contiguous selection as a range of runs', () => {
    expect(formatRunsSubtitle(['5', '6', '7', '8', '9'], OPEN)).toBe('Runs 5-9')
  })

  test('counts a sparse selection before its span, so it never reads as a range', () => {
    expect(formatRunsSubtitle(['1', '4', '5', '9'], OPEN)).toBe('4 runs, 1-9')
  })

  test('orders runs by number, not as text', () => {
    expect(formatRunsSubtitle(['10', '8', '9'], OPEN)).toBe('Runs 8-10')
  })

  test('counts a run picked twice once', () => {
    expect(formatRunsSubtitle(['1', '1', '2', '3'], OPEN)).toBe('Runs 1-3')
  })

  test("names a single guest proposal's run with its proposal", () => {
    expect(formatRunsSubtitle(['900485:1'], OPEN)).toBe('p900485 · run 1')
  })

  test('counts runs of more than one proposal by run and proposal', () => {
    expect(formatRunsSubtitle(['1', '2', '900485:1'], OPEN)).toBe(
      '3 runs of 2 proposals'
    )
  })

  test('counts several runs of one guest proposal under its proposal', () => {
    expect(formatRunsSubtitle(['900485:1', '900485:2'], OPEN)).toBe(
      '2 runs of p900485'
    )
  })
})

describe('formatUrl', () => {
  test('turns an empty string into a root slash', () => {
    expect(formatUrl('')).toBe('/')
  })

  test('appends a trailing slash', () => {
    expect(formatUrl('x')).toBe('x/')
  })

  test('leaves an existing trailing slash intact', () => {
    expect(formatUrl('x/')).toBe('x/')
  })
})
