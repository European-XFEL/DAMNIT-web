import { renderHook } from 'vitest-browser-react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { PLOT_WINDOW_FRAME } from '#src/features/dashboard/dashboard.constants'
import { useGrowPopup } from '#src/features/plots/hooks/use-grow-popup'
import type { PlotData } from '#src/features/plots/plots.types'
import type { Size } from '#src/utils/popup'

vi.mock('#src/utils/popup', async (importOriginal) => ({
  ...(await importOriginal<typeof import('#src/utils/popup')>()),
  openingSize: { width: 960, height: 640 },
}))

const WINDOW_MANAGER_CAP = 670
const RESIZE_LANDS_MS = 30
const REMOTE_DISPLAY_RESIZE_LANDS_MS = 300

let resizeLandsMs: number

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  resizeLandsMs = RESIZE_LANDS_MS
  vi.stubGlobal('name', 'popup:/proposal/6996/plots/preview?y=xpcs_saxs&window')

  let windowSize = { width: 960, height: 640 }
  const currentWidth = () => windowSize.width
  const currentHeight = () => windowSize.height
  vi.spyOn(window, 'innerWidth', 'get').mockImplementation(currentWidth)
  vi.spyOn(window, 'innerHeight', 'get').mockImplementation(currentHeight)
  vi.spyOn(window, 'outerWidth', 'get').mockImplementation(currentWidth)
  vi.spyOn(window, 'outerHeight', 'get').mockImplementation(currentHeight)

  // The screen's own cap has its unit tests. This screen has room for every
  // grow, so the window manager caps here.
  vi.stubGlobal('screen', {
    availLeft: 0,
    availTop: 0,
    availWidth: 3840,
    availHeight: 2160,
  })

  // A window manager answers each resize a moment later, capped in height.
  vi.spyOn(window, 'resizeTo').mockImplementation((width, height) => {
    setTimeout(() => {
      windowSize = { width, height: Math.min(height, WINDOW_MANAGER_CAP) }
      window.dispatchEvent(new Event('resize'))
    }, resizeLandsMs)
  })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function heatmap(rows: number) {
  return {
    traces: [{ y: { value: Array.from({ length: rows }, (_, row) => row) } }],
    meta: { type: 'heatmap' },
  } as unknown as PlotData
}

function figure({ width, height }: Size) {
  return {
    traces: [{ data: { value: 'data:image/png;base64,iVBOR' } }],
    meta: { type: 'image', shape: [height, width] },
  } as unknown as PlotData
}

// Two chunks of a heatmap's preview land before the first resize does.
test('a popup capped on two quick grows still grows for a later plot', async () => {
  // Two quick grows, both capped
  const { rerender } = await renderHook(
    (props) => useGrowPopup(heatmap(props!.rows), PLOT_WINDOW_FRAME),
    { initialProps: { rows: 28 } }
  )
  await rerender({ rows: 30 })
  vi.advanceTimersByTime(RESIZE_LANDS_MS)
  expect(window.innerHeight).toBe(WINDOW_MANAGER_CAP)

  // A later, taller plot
  await rerender({ rows: 32 })

  expect(window.resizeTo).toHaveBeenLastCalledWith(960, 777)
})

test('a popup capped on the second of two quick grows still grows for a later plot', async () => {
  // Two quick grows, the second one capped
  const { rerender } = await renderHook(
    (props) => useGrowPopup(heatmap(props!.rows), PLOT_WINDOW_FRAME),
    { initialProps: { rows: 26 } }
  )
  await rerender({ rows: 28 })
  vi.advanceTimersByTime(RESIZE_LANDS_MS)
  expect(window.innerHeight).toBe(WINDOW_MANAGER_CAP)

  // A later, taller plot
  await rerender({ rows: 30 })

  expect(window.resizeTo).toHaveBeenLastCalledWith(960, 737)
})

test('a popup capped on a grow that lands late still grows for a later plot', async () => {
  // A grow over a remote display, capped
  resizeLandsMs = REMOTE_DISPLAY_RESIZE_LANDS_MS
  const { rerender } = await renderHook(
    (props) => useGrowPopup(heatmap(props!.rows), PLOT_WINDOW_FRAME),
    { initialProps: { rows: 28 } }
  )
  vi.advanceTimersByTime(REMOTE_DISPLAY_RESIZE_LANDS_MS)
  expect(window.innerHeight).toBe(WINDOW_MANAGER_CAP)

  // A later, taller plot
  await rerender({ rows: 30 })

  expect(window.resizeTo).toHaveBeenLastCalledWith(960, 737)
})

// The second grow starts below the first one's target, which the window
// never reaches.
test('a popup capped on two quick grows of both sides still grows for a later plot', async () => {
  // Two quick grows, wider and taller, both capped
  const { rerender } = await renderHook(
    (props) => useGrowPopup(figure(props!), PLOT_WINDOW_FRAME),
    { initialProps: { width: 1100, height: 600 } }
  )
  await rerender({ width: 1300, height: 620 })
  vi.advanceTimersByTime(RESIZE_LANDS_MS)
  expect(window.innerHeight).toBe(WINDOW_MANAGER_CAP)

  // A later, taller plot
  await rerender({ width: 1300, height: 700 })

  expect(window.resizeTo).toHaveBeenLastCalledWith(1340, 837)
})
