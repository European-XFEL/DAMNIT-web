import type { MouseEvent } from 'react'
import { randomId } from '@mantine/hooks'

export type Size = { width: number; height: number }

const POPUP_SIZE = 'width=960,height=640'

// The name outlasts a reload and the opener's closing, where Chromium's
// `menubar.visible` does not. A tab, or a window another page named, lacks it.
const POPUP_NAME_PREFIX = 'popup:'

// Size features with no toolbar make the browser open a popup, not a tab, and a
// window named by its address takes the next click on the same link.
export function openPopup(event: MouseEvent<HTMLAnchorElement>) {
  if (!isPlainClick(event)) {
    return
  }

  const { href } = event.currentTarget

  // No address finds the plot's open popup without reloading it, so it keeps
  // its zoom. A blocked popup leaves the click to the link, which opens a tab.
  const popup = window.open('', `${POPUP_NAME_PREFIX}${href}`, POPUP_SIZE)
  if (popup === null) {
    return
  }

  event.preventDefault()
  if (popup.location.href !== href) {
    popup.location.href = href
  }
}

export function isPlainClick(event: MouseEvent<HTMLAnchorElement>) {
  const modified =
    event.ctrlKey || event.metaKey || event.shiftKey || event.altKey

  return event.button === 0 && !modified
}

export function isPopup() {
  return window.name.startsWith(POPUP_NAME_PREFIX)
}

// Windows Chrome at 125 % scaling opened a 960 x 640 popup at 968 x 659. A
// reload, or a later page in the window, may follow a resize by hand.
export function readOpeningSize(): Size | undefined {
  const [navigation] = performance.getEntriesByType(
    'navigation'
  ) as PerformanceNavigationTiming[]
  const firstPage = navigation?.type === 'navigate' && history.length === 1
  if (!firstPage || !isPopup()) {
    return undefined
  }

  return { width: window.innerWidth, height: window.innerHeight }
}

// Read as the app starts, before any request, so a popup resized by hand while
// its plot loads reads as resized.
export const openingSize = readOpeningSize()

// Chromium grows the page 1 px short.
const TOLERANCE_PX = 1

// A popup resized by hand reads none of the sizes the app gave it, so it keeps
// the one it has.
export function popupMayGrow(appSizes: Size[]) {
  const atAppSize = appSizes.some(
    ({ width, height }) =>
      Math.abs(window.innerWidth - width) <= TOLERANCE_PX &&
      Math.abs(window.innerHeight - height) <= TOLERANCE_PX
  )

  return isPopup() && atAppSize
}

type GrewTowardOptions = { from: Size; to: Size }

// The screen may cap a grow short of its target. A resize by hand that lands
// while the app's is pending reads smaller than where it started, or past it.
export function grewToward({ from, to }: GrewTowardOptions) {
  const { innerWidth: width, innerHeight: height } = window

  return (
    width >= from.width - TOLERANCE_PX &&
    width <= to.width + TOLERANCE_PX &&
    height >= from.height - TOLERANCE_PX &&
    height <= to.height + TOLERANCE_PX
  )
}

// Firefox under XFCE's window manager lets a window grow past the screen, where
// Chromium stops it at the edge. A popup dragged past the edge keeps its size.
export function capToScreen({ width, height }: Size) {
  // Chromium and Firefox both give the screen's place on the desktop, which
  // TypeScript's DOM types leave out.
  const { availLeft, availTop, availWidth, availHeight } =
    window.screen as Screen & { availLeft: number; availTop: number }
  const room = {
    width: availLeft + availWidth - window.screenX,
    height: availTop + availHeight - window.screenY,
  }

  return {
    width: Math.max(window.outerWidth, Math.min(width, room.width)),
    height: Math.max(window.outerHeight, Math.min(height, room.height)),
  }
}

// A popup opens this name to bring the dashboard forward.
export function nameDashboardWindow() {
  if (window.name === '' || isPopup()) {
    window.name = randomId('dashboard:')
  }
}
