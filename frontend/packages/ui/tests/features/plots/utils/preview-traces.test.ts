import { expect, test } from 'vitest'

import { encodeFloat32, encodeFloat64 } from '@damnit-frontend/shared/mocks'
import type { PreviewData } from '#src/features/plots/preview-plot.types'
import {
  toPlotMeta,
  toPlotTrace,
} from '#src/features/plots/utils/preview-traces'

// The backend names a 2-D array's dims [y, x], so these coords are far enough
// apart to tell a swapped axis from a correct one.
const twoDimensional: PreviewData = {
  __typename: 'PreviewData',
  dtype: 'array2d',
  name: 'scan',
  dims: ['y', 'x'],
  shape: [2, 3],
  coords: { y: encodeFloat64([10, 11]), x: encodeFloat64([20, 21, 22]) },
  data: encodeFloat32([1, 2, 3, 4, 5, 6]),
}

// Mirrors data/1/xgm_intensity.json: the backend keeps the DataArray's own
// source name and only falls back to the variable name when it has none.
const oneDimensional: PreviewData = {
  __typename: 'PreviewData',
  dtype: 'array1d',
  name: 'SA2_XTD1_XGM_XGM_DOOCS:output.data.intensityTD',
  dims: ['pulseIndex'],
  shape: [3],
  coords: { pulseIndex: encodeFloat64([0, 1, 2]) },
  data: encodeFloat64([1, null, 3]),
}

test('a 2-D preview keeps only the colormap range from attrs', () => {
  // `attrs` also carries whatever the context file left on the array. Spreading
  // it whole put one run's own metadata on a plot that draws every run.
  const meta = toPlotMeta({
    ...twoDimensional,
    attrs: { colormap_range: [0, 4], sample_id: 'run-7-only' },
  })

  expect(meta).toEqual({
    type: 'heatmap',
    colormap_range: [0, 4],
  })
})

test('a 1-D preview names its x axis from the dim and its y from the source', () => {
  expect(toPlotMeta(oneDimensional)).toEqual({
    type: 'line',
    x: { name: 'pulseIndex' },
    y: { name: 'SA2_XTD1_XGM_XGM_DOOCS:output.data.intensityTD' },
  })
})

test('an image preview keeps the shape the picture is drawn at', () => {
  // The image is the only kind drawn at its shape, so only it keeps one.
  const meta = toPlotMeta({
    __typename: 'PreviewData',
    dtype: 'image',
    name: 'xpcs_saxs_plot',
    dims: ['y', 'x'],
    shape: [480, 640],
    data: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAIAAAACUFjq',
  })

  expect(meta).toEqual({ type: 'image', shape: [480, 640] })
})

test('a 2-D preview reads its rows from the shape and maps the first dim to y', () => {
  const trace = toPlotTrace(twoDimensional, { name: 'Run 7' })

  expect(trace.x).toEqual({ name: 'x', value: [20, 21, 22] })
  expect(trace.y).toEqual({ name: 'y', value: [10, 11] })
  expect(trace.z).toEqual({
    name: 'Run 7',
    value: [new Float32Array([1, 2, 3]), new Float32Array([4, 5, 6])],
  })
})

test('a 1-D preview plots its own dim against the run values, a gap as NaN', () => {
  // A Unix time, which float32 would round to a multiple of 128
  const trace = toPlotTrace(
    { ...oneDimensional, data: encodeFloat64([1_700_000_001, null, 3]) },
    { name: 'Run 7' }
  )

  expect(trace.x).toEqual({ name: 'pulseIndex', value: [0, 1, 2] })
  expect(trace.y).toEqual({ name: 'Run 7', value: [1_700_000_001, NaN, 3] })
})

test('a coord of labels comes through as the list it arrived as', () => {
  const trace = toPlotTrace(
    { ...oneDimensional, coords: { pulseIndex: ['a', 'b', 'c'] } },
    { name: 'Run 7' }
  )

  expect(trace.x?.value).toEqual(['a', 'b', 'c'])
})
