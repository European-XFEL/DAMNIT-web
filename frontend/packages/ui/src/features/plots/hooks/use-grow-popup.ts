import { useEffect, useRef, useState } from 'react'

import type { PlotData } from '#src/features/plots/plots.types'
import { popupSizeForPlot } from '#src/features/plots/utils/plot-size'
import {
  capToScreen,
  grewToward,
  openingSize,
  popupMayGrow,
  type Size,
} from '#src/utils/popup'

// No resize event comes from a browser that ignores `resizeTo`, or from a
// window the screen already caps. The plot draws after this at the latest.
const RESIZE_WAIT_MS = 250

// A remote display, such as FastX, can answer a resize after the plot drew.
const RECORD_WAIT_MS = 1000

// A larger default font in the browser scales everything Mantine sizes in rem.
function readFontScale() {
  return parseFloat(getComputedStyle(document.documentElement).fontSize) / 16
}

/** @returns true while the plot should wait, so it first paints at the new size. */
export function useGrowPopup(plot: PlotData, frame: Size) {
  const [fontScale] = useState(readFontScale)
  const [painted, setPainted] = useState(false)

  const size =
    openingSize &&
    popupSizeForPlot(plot, { frame, fontScale, opening: openingSize })
  const openingSizes = openingSize === undefined ? [] : [openingSize]
  const waiting = !painted && size !== undefined && popupMayGrow(openingSizes)

  // A plot that fits paints at once, and a later run's larger plot then grows
  // the window under it rather than hiding it again.
  if (!painted && plot.traces.length > 0 && !waiting) {
    setPainted(true)
  }

  useEffect(() => {
    if (!waiting) {
      return
    }

    const done = () => setPainted(true)
    const timer = setTimeout(done, RESIZE_WAIT_MS)
    window.addEventListener('resize', done, { once: true })

    return () => {
      clearTimeout(timer)
      window.removeEventListener('resize', done)
    }
  }, [waiting])

  // At any size the app gave the window, nobody resized it by hand. The size
  // before a pending resize stays in the list, since the window reads it still.
  const appSizes = useRef(openingSizes)
  const browserFrame = useRef<Size>(undefined)
  const width = size?.width
  const height = size?.height
  useEffect(() => {
    if (
      width === undefined ||
      height === undefined ||
      !popupMayGrow(appSizes.current)
    ) {
      return
    }

    // Read before the first resize, since Chromium's outer size then reads
    // the pending one, and a second call made before it lands would add up.
    browserFrame.current ??= {
      width: window.outerWidth - window.innerWidth,
      height: window.outerHeight - window.innerHeight,
    }

    // A smaller plot after a larger one asks for no change, so no resize
    // event comes, and only a hand could send one.
    const last = appSizes.current[appSizes.current.length - 1]
    if (width <= last.width && height <= last.height) {
      return
    }

    const target = {
      width: Math.max(width, last.width),
      height: Math.max(height, last.height),
    }
    appSizes.current.push(target)

    // The screen or the window manager may cap the window, so the size it
    // reaches is the app's too. A later resize is someone's hand. An earlier
    // grow may never reach its target, so this one starts from the window.
    const from = { width: window.innerWidth, height: window.innerHeight }
    const recordReached = () => {
      if (grewToward({ from, to: target })) {
        appSizes.current.push({
          width: window.innerWidth,
          height: window.innerHeight,
        })
      }
    }

    // An earlier grow's event can land first, and no cleanup ends the record,
    // since the resize lands anyway, also after StrictMode's second run.
    window.addEventListener('resize', recordReached)
    setTimeout(() => {
      window.removeEventListener('resize', recordReached)
    }, RECORD_WAIT_MS)

    const outer = capToScreen({
      width: target.width + browserFrame.current.width,
      height: target.height + browserFrame.current.height,
    })
    window.resizeTo(outer.width, outer.height)
  }, [width, height])

  return waiting
}
