type TraceChannel<T> = {
  value: T
  name: string
}

// A coord of labels or dates is text.
type AxisValues = (number | string)[]

export type PlotTrace = {
  x?: TraceChannel<AxisValues>
  y?: TraceChannel<AxisValues>
  z?: TraceChannel<ArrayLike<number>[]>
  data?: TraceChannel<unknown>
}

type TraceMeta = {
  name: string
}

export type PlotMeta = {
  type: string

  // Traces
  x?: TraceMeta
  y?: TraceMeta
  z?: TraceMeta
  data?: TraceMeta

  // Optional: images, height then width
  shape?: [number, number]

  // Optional: 2D images
  colormap_range?: [number, number]
}

export type PlotData = {
  traces: PlotTrace[]
  meta: PlotMeta
}

export type SingleRunKind = 'image' | 'heatmap'
