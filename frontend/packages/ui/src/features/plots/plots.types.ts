type TraceChannel<T> = {
  value: T
  name: string
}

// A coord of labels or dates is text.
type AxisValues = (number | string)[]

export type PlotTrace = {
  // Plotly keeps a trace's legend state by this id, else by the trace's place
  // in the list. It ends up in a CSS selector, so it holds no colon or space.
  id?: string
  // The legend's name, in place of the y channel's
  name?: string
  // Each point's name on hover
  text?: string[]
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
