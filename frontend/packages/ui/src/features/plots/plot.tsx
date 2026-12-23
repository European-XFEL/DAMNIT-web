import { useCallback, useRef, type CSSProperties } from 'react'
import plotly from 'plotly.js/dist/plotly'
import Plotly from 'react-plotly.js'
import type {
  Config,
  Data,
  Datum,
  Layout,
  ScatterData,
  Template,
} from 'plotly.js'
import { DEFAULT_THEME } from '@mantine/core'
import cx from 'clsx'

import { getDynamicHeight } from '#src/features/plots/utils/plot-size'
import { FONT_FAMILY_SANS, FONT_SIZES } from '#src/styles/fonts'

import classes from './plot.module.css'
import type { PlotData, PlotMeta, PlotTrace } from './plots.types'
import { loneValueMarkerSizes } from './utils'

// Tick labels and axis titles are supporting text, so both take the small
// sizes, with the titles one step above the ticks.
const PLOT_TEMPLATE = {
  layout: {
    margin: { t: 40 },
    font: {
      family: FONT_FAMILY_SANS,
      size: FONT_SIZES.xs,
      color: DEFAULT_THEME.colors.gray[7],
    },
    // Hover labels ignore layout.font and would fall back to Arial.
    hoverlabel: { font: { family: FONT_FAMILY_SANS, size: FONT_SIZES.xs } },
    xaxis: { automargin: true, title: { font: { size: FONT_SIZES.sm } } },
    yaxis: {
      automargin: true,
      title: { font: { size: FONT_SIZES.sm }, standoff: 20 },
    },
  },
} satisfies Template

type Plot = {
  data: Data[]
  layout?: Layout
  // In px. A plot with none keeps the 16:9 frame.
  ownHeight?: number
}

/*
 * -----------------------------
 *   Scatter and Line Plots
 * -----------------------------
 */

const xyTraces = (traces: PlotTrace[]) =>
  traces.flatMap(({ id, x, y, name, text }) =>
    x?.value == null || y?.value == null
      ? []
      : [
          {
            uid: id,
            x: x.value,
            y: y.value,
            name: name ?? y.name,
            type: 'scatter' as const,
            ...(text && {
              text,
              // The empty <extra> drops the trace's name from beside the point's
              hovertemplate: '%{text}<br>(%{x}, %{y})<extra></extra>',
            }),
          },
        ]
  )

const scatterPlot = ({ traces }: PlotData): Plot => ({
  data: xyTraces(traces).map((trace): ScatterData => ({
    ...trace,
    mode: 'markers',
  })),
})

// With no mode, Plotly draws a line, and adds markers under 20 points.
const linePlot = ({ traces }: PlotData): Plot => ({
  data: xyTraces(traces).map((trace): ScatterData => {
    const loneSizes = loneValueMarkerSizes(trace.y)
    return loneSizes
      ? { ...trace, mode: 'lines+markers', marker: { size: loneSizes } }
      : trace
  }),
})

/*
 * -----------------------------
 *   Heatmap Plot
 * -----------------------------
 */

const heatmapPlot = ({ traces, meta }: PlotData): Plot => {
  const [zmin, zmax] = meta.colormap_range ?? [undefined, undefined]
  const { x, y, z } = traces[0]

  if (!x || !y || !z) {
    throw new Error('Unable to plot heatmap: missing required data.')
  }

  return {
    data: [
      {
        x: x.value,
        y: y.value,
        // Plotly draws rows of typed arrays, but its types take only plain
        // rows or one flat typed array.
        z: z.value as Datum[][],
        type: 'heatmap',
        colorscale: 'Viridis',
        zmin,
        zmax,
      },
    ],
    layout: {
      xaxis: { title: { text: x.name, standoff: 20 } },
      yaxis: { title: { text: y.name }, autorange: 'reversed' },
    },
    ownHeight: getDynamicHeight(y.value?.length),
  }
}

/*
 * -----------------------------
 *   Plot Helpers
 * -----------------------------
 */

const PLOTS = {
  scatter: scatterPlot,
  line: linePlot,
  heatmap: heatmapPlot,
}

type AllowedPlotTypes = keyof typeof PLOTS

function isAllowedPlotType(type: unknown): type is AllowedPlotTypes {
  return typeof type === 'string' && Object.keys(PLOTS).includes(type)
}

type PlotDataOf<T extends AllowedPlotTypes> = PlotData & {
  meta: { type: T }
}

function getPlot<T extends AllowedPlotTypes>(plot: PlotDataOf<T>) {
  return PLOTS[plot.meta.type](plot) as ReturnType<(typeof PLOTS)[T]>
}

/*
 * -----------------------------
 *   Plot Component
 * -----------------------------
 */

type PlotProps = PlotData

const Plot = ({ traces, meta }: PlotProps) => {
  const observer = useRef<ResizeObserver>()
  // react-plotly redraws on a window resize only, and opening the nav narrows
  // the frame with none.
  const followFrame = useCallback((frame: HTMLDivElement | null) => {
    observer.current?.disconnect()
    if (frame === null) {
      return
    }

    observer.current = new ResizeObserver(() => {
      plotly.Plots.resize(frame.firstElementChild as HTMLElement)
    })
    observer.current.observe(frame)
  }, [])

  const defaultLayout = {
    template: PLOT_TEMPLATE,
    autosize: true,
    // Each render is a new figure to Plotly, which would show a trace hidden
    // from the legend again. A new plot remounts this, so a fixed value holds.
    legend: { uirevision: true },
    xaxis: { title: { text: meta.x?.name } },
    yaxis: { title: { text: meta.y?.name } },
  } satisfies Layout
  const defaultConfig = {
    displaylogo: false,
    scrollZoom: true,
    // A fixed list, so a Plotly release cannot add a button, as 4 did with one
    // that uploads the plot to Plotly's cloud.
    modeBarButtons: [
      ['toImage'],
      ['zoom2d', 'pan2d'],
      ['zoomIn2d', 'zoomOut2d', 'resetScale2d'],
    ],
  } satisfies Config

  if (!isAllowedPlotType(meta.type)) {
    return null
  }

  const {
    data: plotData,
    layout: plotLayout,
    ownHeight,
  } = getPlot({
    traces,
    meta: meta as PlotMeta & { type: AllowedPlotTypes },
  })

  return (
    <div
      ref={followFrame}
      className={cx(
        classes.frame,
        ownHeight === undefined ? classes.wide : classes.tall
      )}
      style={
        ownHeight === undefined
          ? undefined
          : ({ '--own-height': `${ownHeight}px` } as CSSProperties)
      }
    >
      <Plotly
        data={plotData}
        layout={{ ...defaultLayout, ...plotLayout }}
        config={defaultConfig}
        style={{ width: '100%', height: '100%' }}
        data-testid="js-plotly-plot"
      />
    </div>
  )
}

export default Plot
