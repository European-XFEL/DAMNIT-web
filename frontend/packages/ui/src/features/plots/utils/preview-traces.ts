import { chunk } from 'lodash-es'

import type { PlotMeta, PlotTrace } from '#src/features/plots/plots.types'
import type {
  PreviewCoords,
  PreviewData,
  PreviewScalar,
} from '#src/features/plots/preview-plot.types'

// A loop, since a callback per byte took 250 ms on a 1000 by 1000 heatmap.
function decodeBase64(text: string) {
  const binary = atob(text)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i)
  }

  return bytes.buffer
}

// A line's values come as float64 bytes and a heatmap's as float32, little-endian
// as every browser runs. NaN stays NaN, which a line draws as a gap.
function decodeValues(text: string, dtype: 'array1d' | 'array2d') {
  const buffer = decodeBase64(text)

  return Array.from(
    dtype === 'array1d' ? new Float64Array(buffer) : new Float32Array(buffer)
  )
}

function decodeCoord(coords: PreviewCoords | null | undefined, dim: string) {
  const coord = coords?.[dim] ?? []
  return typeof coord === 'string' ? decodeValues(coord, 'array1d') : coord
}

// The plot renders on every cache broadcast, and the cache hands back each
// cell's own preview object while it is unchanged, so each one is decoded once.
const traces = new WeakMap<PreviewData, PlotTrace>()

type ToPlotTraceOptions = { run: string }

export function toPlotTrace(
  value: PreviewData,
  { run }: ToPlotTraceOptions
): PlotTrace {
  const cached = traces.get(value)
  if (cached) {
    return cached
  }

  const trace = decodePlotTrace(value, { run })
  traces.set(value, trace)

  return trace
}

// A preview's data is typed only by its `dtype`, and only once the data request
// has brought it. Each branch reads it as Plot expects for that kind of trace.
function decodePlotTrace(
  value: PreviewData,
  { run }: ToPlotTraceOptions
): PlotTrace {
  switch (value.dtype) {
    case 'array1d': {
      const dim = value.dims[0]
      return {
        x: { name: dim, value: decodeCoord(value.coords, dim) },
        y: {
          name: `Run ${run}`,
          value: decodeValues(value.data as string, value.dtype),
        },
      }
    }
    case 'array2d': {
      const [y, x] = value.dims.map((axis) => ({
        name: axis,
        value: decodeCoord(value.coords, axis),
      }))
      const rows = decodeValues(value.data as string, value.dtype)
      return {
        x,
        y,
        z: { name: `Run ${run}`, value: chunk(rows, value.shape[1]) },
      }
    }
    default:
      // Everything left plots as a bare value. A new array dtype has to be
      // given its own branch above before it builds.
      value satisfies PreviewScalar

      return { data: { name: `Run ${run}`, value: value.data } }
  }
}

export function toPlotMeta(value: PreviewData): PlotMeta {
  const meta: PlotMeta = { type: 'unsupported' }

  switch (value.dtype) {
    case 'array1d':
      meta.x = { name: value.dims[0] }
      meta.y = { name: value.name }
      meta.type = 'line'
      break
    case 'array2d':
      meta.type = 'heatmap'
      break
    case 'image': {
      meta.type = 'image'
      const [height, width] = value.shape
      if (height !== undefined && width !== undefined) {
        meta.shape = [height, width]
      }
      break
    }
    case 'number':
    case 'string':
    case 'boolean':
    case 'timestamp':
      meta.type = 'scalar'
      break
    default:
      // A new dtype has to be drawn here before it builds. An unknown one at
      // runtime means a mismatched API, and stays unsupported.
      value satisfies never
  }

  // Only the attributes the plot declares. `attrs` also carries whatever the
  // context file left on the array, and spreading it whole put a single run's
  // arbitrary metadata on a plot that draws every run.
  const colormapRange = value.attrs?.colormap_range

  return {
    ...(colormapRange ? { colormap_range: colormapRange } : {}),
    ...meta,
  }
}
