import type {
  PREVIEW_ARRAY_DTYPES,
  PREVIEW_SCALAR_DTYPES,
} from '@damnit-frontend/shared/constants'

// `colormap_range` describes one run alone: its own 1-99% quantiles. The rest
// is whatever the context file left on the array.
type PreviewAttrs = {
  colormap_range?: [number, number]
  [attr: string]: unknown
}

// A numeric coord arrives as base64 of float64 bytes, and dates or labels as a
// list.
export type PreviewCoords = Record<string, string | (string | number)[]>

type PreviewDataBase = {
  __typename: 'PreviewData'
  name: string
  dims: string[]
  shape: number[]
  // Only the data request brings these.
  coords?: PreviewCoords | null
  attrs?: PreviewAttrs | null
  data?: unknown
  computed_at?: number | null
}

// A 1-D or 2-D array, whose `data` is base64 of float64 bytes for a line and
// float32 for a heatmap, in row order.
type PreviewArray = PreviewDataBase & {
  dtype: (typeof PREVIEW_ARRAY_DTYPES)[number]
}

// A single value with nothing to plot it against. A picture arrives already
// rendered to a base64 png.
export type PreviewScalar = PreviewDataBase & {
  dtype: Exclude<(typeof PREVIEW_SCALAR_DTYPES)[number], 'none'>
}

export type PreviewData = PreviewArray | PreviewScalar

export type PreviewReason = 'missing' | 'too_large' | 'unsupported'

export type PreviewUnavailable = {
  __typename: 'PreviewUnavailable'
  reason: PreviewReason
  detail: string | null
}

export type CellPreview = PreviewData | PreviewUnavailable
