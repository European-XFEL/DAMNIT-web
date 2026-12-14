import { range } from 'lodash-es'
import { expect, test } from 'vitest'

import type { PlotData } from '#src/features/plots/plots.types'
import { popupSizeForPlot } from '#src/features/plots/utils/plot-size'
import type { Size } from '#src/utils/popup'

// Padding 2 x 20 and 2 x 14, with the plot window's 40 px header, the view
// toolbar's 40 px row and 1 px rule, and the 28 px footer.
const FRAME = { width: 40, height: 137 }

// Chromium on Linux opens the 960 x 640 popup 1 px short, and Windows Chrome
// at 125 % scaling opens it at 968 x 659.
const CHROMIUM_OPENING = { width: 960, height: 639 }
const WINDOWS_OPENING = { width: 968, height: 659 }

function figure({ width, height }: Size): PlotData {
  return {
    traces: [
      { data: { name: 'Run 15', value: 'data:image/png;base64,iVBOR' } },
    ],
    meta: { type: 'image', shape: [height, width] },
  }
}

function heatmap(rows: number) {
  return {
    traces: [
      {
        x: { name: 'q', value: range(100) },
        y: { name: 'pulse', value: range(rows) },
        z: { name: 'Run 15', value: range(rows).map(() => range(100)) },
      },
    ],
    meta: { type: 'heatmap' },
  }
}

// A preview of a 1-D array and a summary plot both draw as this.
const linePlot = {
  traces: [
    {
      x: { name: 'delay', value: [0.1, 0.2, 0.4] },
      y: { name: 'Run 15', value: [1.4, 1.2, 1.1] },
    },
  ],
  meta: { type: 'scatter', x: { name: 'delay' }, y: { name: 'g2' } },
}

test.each<{
  name: string
  plot: PlotData
  fontScale: number
  opening: Size
  size: unknown
}>([
  {
    name: 'a 1700 x 600 figure grows the popup to show it whole',
    plot: figure({ width: 1700, height: 600 }),
    fontScale: 1,
    opening: CHROMIUM_OPENING,
    size: { width: 1740, height: 737 },
  },
  {
    name: 'a 400 x 300 figure fits the opening size',
    plot: figure({ width: 400, height: 300 }),
    fontScale: 1,
    opening: CHROMIUM_OPENING,
    size: undefined,
  },
  {
    name: 'a figure 1 px taller than the opening height grows the popup by 1 px',
    plot: figure({ width: 800, height: 503 }),
    fontScale: 1,
    opening: CHROMIUM_OPENING,
    size: { width: 960, height: 640 },
  },
  {
    name: 'a heatmap of 26 rows fits a popup the browser opened larger than asked',
    plot: heatmap(26),
    fontScale: 1,
    opening: WINDOWS_OPENING,
    size: undefined,
  },
  {
    name: 'a heatmap of 30 rows grows the popup in height only',
    plot: heatmap(30),
    fontScale: 1,
    opening: CHROMIUM_OPENING,
    size: { width: 960, height: 737 },
  },
  {
    name: 'a heatmap of 50 rows grows the popup to its 720 px cap',
    plot: heatmap(50),
    fontScale: 1,
    opening: CHROMIUM_OPENING,
    size: { width: 960, height: 857 },
  },
  {
    name: 'a line plot keeps the opening size',
    plot: linePlot,
    fontScale: 1,
    opening: CHROMIUM_OPENING,
    size: undefined,
  },
  {
    name: 'a 1700 x 600 figure at a 20 px default font grows the popup to its larger size',
    plot: figure({ width: 1700, height: 600 }),
    fontScale: 1.25,
    opening: CHROMIUM_OPENING,
    size: { width: 2175, height: 922 },
  },
  {
    name: 'a heatmap of 30 rows at a 20 px default font grows by the larger frame alone',
    plot: heatmap(30),
    fontScale: 1.25,
    opening: CHROMIUM_OPENING,
    size: { width: 960, height: 772 },
  },
])('$name', ({ plot, fontScale, opening, size }) => {
  expect(popupSizeForPlot(plot, { frame: FRAME, fontScale, opening })).toEqual(
    size
  )
})
