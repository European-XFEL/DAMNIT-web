import { times } from 'lodash-es'
import { render } from 'vitest-browser-react'
import { userEvent } from 'vitest/browser'
import { expect, test, vi } from 'vitest'

import Plot from '#src/features/plots/plot'
import type { PlotMeta, PlotTrace } from '#src/features/plots/plots.types'

const pulses = times(200, (index) => index)

// Plotly's SVG nodes carry no role or text, so no locator reaches them and
// the tests query them by class.
async function renderPulsePlot(y: number[], meta: PlotMeta) {
  const { container } = await render(
    <Plot
      traces={[
        {
          x: { name: 'pulseIndex', value: pulses },
          y: { name: 'Run 7', value: y },
        },
      ]}
      meta={meta}
    />
  )

  await vi.waitFor(() =>
    expect(container.querySelector('.scatterlayer .trace')).not.toBeNull()
  )
  return container
}

test.each([
  { type: 'line', drawn: 'a line', lines: 1, points: 0 },
  { type: 'scatter', drawn: 'markers only', lines: 0, points: 200 },
] as const)('a $type plot draws $drawn', async ({ type, lines, points }) => {
  const container = await renderPulsePlot(
    pulses.map((i) => Math.sin(i / 10)),
    { type }
  )

  expect(container.querySelectorAll('.scatterlayer .js-line')).toHaveLength(
    lines
  )
  expect(container.querySelectorAll('.scatterlayer .point')).toHaveLength(
    points
  )
})

test('a line of 20 or more points draws a marker at each lone value', async () => {
  const readings = new Map([
    [10, 0.5],
    [50, 0.7],
    [120, 0.2],
  ])
  const container = await renderPulsePlot(
    pulses.map((i) => readings.get(i) ?? NaN),
    { type: 'line' }
  )

  expect(container.querySelectorAll('.scatterlayer .point')).toHaveLength(3)
})

test('a proposal hidden from the legend stays hidden when a new run arrives', async () => {
  const meta: PlotMeta = { type: 'scatter' }
  const guest: PlotTrace = {
    name: 'p5397',
    x: { name: 'run', value: [40] },
    y: { name: 'energy', value: [1409] },
  }
  const { container, rerender } = await render(
    <Plot
      traces={[
        {
          name: 'p6996',
          x: { name: 'run', value: [39, 40] },
          y: { name: 'energy', value: [880, 883] },
        },
        guest,
      ]}
      meta={meta}
    />
  )
  const drawnTraces = () => container.querySelectorAll('.scatterlayer .trace')
  await vi.waitFor(() => expect(drawnTraces()).toHaveLength(2))

  // Hide p5397 from the legend
  await userEvent.click(container.querySelectorAll('.legend .legendtoggle')[1])
  await vi.waitFor(() => expect(drawnTraces()).toHaveLength(1))

  // p6996's run 41 arrives
  await rerender(
    <Plot
      traces={[
        {
          name: 'p6996',
          x: { name: 'run', value: [39, 40, 41] },
          y: { name: 'energy', value: [880, 883, 881] },
        },
        guest,
      ]}
      meta={meta}
    />
  )
  await vi.waitFor(() =>
    expect(container.querySelectorAll('.scatterlayer .point')).toHaveLength(3)
  )
  expect(drawnTraces()).toHaveLength(1)
})

test('a proposal hidden from the legend stays hidden when a proposal arrives in front of it', async () => {
  const meta: PlotMeta = { type: 'scatter' }
  const host: PlotTrace = {
    id: '6996',
    name: 'p6996',
    x: { name: 'run', value: [39, 40] },
    y: { name: 'energy', value: [880, 883] },
  }
  const hidden: PlotTrace = {
    id: '900485',
    name: 'p900485',
    x: { name: 'run', value: [1, 2, 3] },
    y: { name: 'energy', value: [512, 515, 519] },
  }
  const { container, rerender } = await render(
    <Plot traces={[host, hidden]} meta={meta} />
  )
  const drawnPoints = () => container.querySelectorAll('.scatterlayer .point')
  await vi.waitFor(() => expect(drawnPoints()).toHaveLength(5))

  // Hide p900485 from the legend
  await userEvent.click(container.querySelectorAll('.legend .legendtoggle')[1])
  await vi.waitFor(() => expect(drawnPoints()).toHaveLength(2))

  // p5397's run 40 arrives, sorted in front of p900485
  await rerender(
    <Plot
      traces={[
        host,
        {
          id: '5397',
          name: 'p5397',
          x: { name: 'run', value: [40] },
          y: { name: 'energy', value: [1409] },
        },
        hidden,
      ]}
      meta={meta}
    />
  )
  await vi.waitFor(() =>
    expect(container.querySelectorAll('.scatterlayer .trace')).toHaveLength(2)
  )
  expect(drawnPoints()).toHaveLength(3)
})
