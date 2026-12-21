import { describe, expect, test } from 'vitest'

import { fitText } from '#src/features/table/utils/fit-text'

// Every character 7 px wide, the ellipsis included.
const measure = (text: string) => Array.from(text).length * 7

describe('fitText', () => {
  test('gives a text that fits back whole', () => {
    expect(fitText('Dark run', { width: 79, measure })).toBe('Dark run')
  })

  test('cuts a long text to an ellipsis within the width', () => {
    const drawn = fitText('Beam lost after 200 trains', { width: 79, measure })

    expect(drawn).toBe('Beam lost \u2026')
    expect(measure(drawn)).toBeLessThanOrEqual(79)
  })

  test('ends a first line that fits in an ellipsis when more lines follow', () => {
    expect(fitText('Dark run\nno beam', { width: 79, measure })).toBe(
      'Dark run\u2026'
    )
  })

  test('gives the ellipsis alone where one letter does not fit beside it', () => {
    expect(fitText('Dark run', { width: 10, measure })).toBe('\u2026')
  })
})
