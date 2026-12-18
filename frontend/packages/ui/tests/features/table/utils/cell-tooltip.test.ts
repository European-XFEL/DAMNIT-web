import { describe, expect, test } from 'vitest'

import { cellTooltip } from '#src/features/table/utils/cell-tooltip'
import { serverCell } from '#tests/support/cells'

const RUN = { database: '900485', proposal: '900485', run: 12 }
const IMAGE = 'data:image/png;base64,iVBORw0KGgo='
// Every character 7 px wide, so 14 of them fill a 100 px cell.
const measureText = (text: string) => text.length * 7
const MIDDLE = { normalizedX: 0.5, contentWidth: 100, measureText }

describe('cellTooltip', () => {
  test('shows an error before the value', () => {
    const error = {
      cls: 'KeyError',
      message: "No source 'SA1_XTD2_XGM/XGM/DOOCS'",
    }
    const cell = serverCell({
      ...RUN,
      name: 'detector',
      value: IMAGE,
      dtype: 'image',
      error,
    })

    expect(cellTooltip(cell, MIDDLE)).toEqual({ kind: 'error', error })
  })

  test('shows an image', () => {
    const cell = serverCell({
      ...RUN,
      name: 'detector',
      value: IMAGE,
      dtype: 'image',
    })

    expect(cellTooltip(cell, MIDDLE)).toEqual({ kind: 'image', src: IMAGE })
  })

  test('shows nothing for an image with no data', () => {
    const cell = serverCell({
      ...RUN,
      name: 'detector',
      value: '',
      dtype: 'image',
    })

    expect(cellTooltip(cell, MIDDLE)).toBeUndefined()
  })

  // The pointer 0.37 of the way across 0.1 to 0.8 is at x 0.359.
  test('shows the stored point nearest the pointer', () => {
    const g2 = { x: [0.1, 0.2, 0.4, 0.8], y: [1.3, 1.21, 1.08, 1.02] }
    const cell = serverCell({ ...RUN, name: 'g2', value: g2, dtype: 'array1d' })

    const pointer = { normalizedX: 0.37, contentWidth: 100, measureText }

    expect(cellTooltip(cell, pointer)).toEqual({
      kind: 'sparkline',
      x: 0.4,
      y: 1.08,
    })
  })

  test('shows nothing for an empty array', () => {
    const empty = { x: [], y: [] }
    const cell = serverCell({
      ...RUN,
      name: 'g2',
      value: empty,
      dtype: 'array1d',
    })

    expect(cellTooltip(cell, MIDDLE)).toBeUndefined()
  })

  test('shows nothing for a number', () => {
    const cell = serverCell({ ...RUN, name: 'photon_energy', value: 9.3 })

    expect(cellTooltip(cell, MIDDLE)).toBeUndefined()
  })

  test('shows nothing for a text that fits', () => {
    const cell = serverCell({
      ...RUN,
      name: 'comment',
      value: 'Dark run',
      dtype: 'string',
    })

    expect(cellTooltip(cell, MIDDLE)).toBeUndefined()
  })

  test('shows a text wider than its cell whole', () => {
    const value = 'Beam lost after 200 trains'
    const cell = serverCell({ ...RUN, name: 'comment', value, dtype: 'string' })

    expect(cellTooltip(cell, MIDDLE)).toEqual({ kind: 'text', text: value })
  })

  test('shows a text of two lines whole', () => {
    const value = 'Dark run\nno beam'
    const cell = serverCell({ ...RUN, name: 'motor', value, dtype: 'string' })

    expect(cellTooltip(cell, MIDDLE)).toEqual({ kind: 'text', text: value })
  })

  test('shows a cut comment with its break as a space', () => {
    const value = 'Beam lost after 200 trains\nretuned'
    const cell = serverCell({ ...RUN, name: 'comment', value, dtype: 'string' })

    expect(cellTooltip(cell, MIDDLE)).toEqual({
      kind: 'text',
      text: 'Beam lost after 200 trains retuned',
    })
  })
})
