import { clamp } from 'lodash-es'

import type { PlotData } from '#src/features/plots/plots.types'
import type { Size } from '#src/utils/popup'

export const getDynamicHeight = (height: number) => {
  const yScale = 20
  const minHeight = 400
  const maxHeight = 720

  return clamp(height * yScale, minHeight, maxHeight)
}

// A heatmap takes its view's width, so it has a height of its own and no width.
// Mantine sizes an image in rem, and Plotly a heatmap in px.
function ownSize({ traces, meta }: PlotData, fontScale: number) {
  if (!traces.length) {
    return undefined
  }

  const [height, width] = meta.shape ?? []
  if (meta.type === 'image' && height !== undefined && width !== undefined) {
    return { width: width * fontScale, height: height * fontScale }
  }

  const rows = traces[0].y?.value?.length
  if (meta.type === 'heatmap' && rows !== undefined) {
    return { width: undefined, height: getDynamicHeight(rows) }
  }

  return undefined
}

type PopupSizeForPlotOptions = {
  // At 16 px to the rem, as Mantine counts the header, footer and padding. The
  // toolbar's 1 px rule scales too, so a popup may come out 1 px taller.
  frame: Size
  // The root font size over 16 px.
  fontScale: number
  // The size the popup first loaded at, which the browser may open off the
  // 960 x 640 it was asked for.
  opening: Size
}

export function popupSizeForPlot(
  plot: PlotData,
  { frame, fontScale, opening }: PopupSizeForPlotOptions
) {
  const own = ownSize(plot, fontScale)
  if (own === undefined) {
    return undefined
  }

  const width =
    own.width === undefined
      ? opening.width
      : Math.max(opening.width, Math.ceil(own.width + frame.width * fontScale))
  const height = Math.ceil(own.height + frame.height * fontScale)
  if (width === opening.width && height <= opening.height) {
    return undefined
  }

  return { width, height: Math.max(opening.height, height) }
}
