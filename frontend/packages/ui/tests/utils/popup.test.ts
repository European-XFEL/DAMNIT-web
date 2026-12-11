import type { MouseEvent } from 'react'
import { afterEach, expect, test, vi } from 'vitest'

import {
  capToScreen,
  grewToward,
  nameDashboardWindow,
  openPopup,
  popupMayGrow,
  readOpeningSize,
} from '#src/utils/popup'

const PLOT_HREF =
  'http://localhost/proposal/6996/plots/summary?x=run&y=n_pulses&window'
const POPUP_NAME = `popup:${PLOT_HREF}`
const POPUP_SIZE = 'width=960,height=640'

afterEach(() => {
  vi.unstubAllGlobals()
})

function fakePopup(address: string | null) {
  const navigations: string[] = []
  if (address === null) {
    return { popup: null, navigations }
  }

  const location = {
    get href() {
      return address
    },
    set href(to: string) {
      navigations.push(to)
    },
  }

  return { popup: { location }, navigations }
}

function clickLink(keys: { button?: number; ctrlKey?: boolean } = {}) {
  const event = {
    button: 0,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    altKey: false,
    ...keys,
    currentTarget: { href: PLOT_HREF },
    preventDefault: vi.fn(),
  }
  openPopup(event as unknown as MouseEvent<HTMLAnchorElement>)

  return event
}

test('a click on a plot link opens a new popup, sent to the plot', () => {
  const { popup, navigations } = fakePopup('about:blank')
  const open = vi.fn(() => popup)
  vi.stubGlobal('window', { open })

  const event = clickLink()

  expect(open).toHaveBeenCalledWith('', POPUP_NAME, POPUP_SIZE)
  expect(navigations).toEqual([PLOT_HREF])
  expect(event.preventDefault).toHaveBeenCalledTimes(1)
})

test('a click on a plot link opens the open popup of that plot, left as it is', () => {
  const { popup, navigations } = fakePopup(PLOT_HREF)
  const open = vi.fn(() => popup)
  vi.stubGlobal('window', { open })

  const event = clickLink()

  expect(open).toHaveBeenCalledWith('', POPUP_NAME, POPUP_SIZE)
  expect(navigations).toEqual([])
  expect(event.preventDefault).toHaveBeenCalledTimes(1)
})

test('a click on a plot link opens a tab when the popup is blocked', () => {
  const { popup, navigations } = fakePopup(null)
  const open = vi.fn(() => popup)
  vi.stubGlobal('window', { open })

  const event = clickLink()

  expect(open).toHaveBeenCalledWith('', POPUP_NAME, POPUP_SIZE)
  expect(navigations).toEqual([])
  expect(event.preventDefault).not.toHaveBeenCalled()
})

test('a middle-click on a plot link is left to the browser', () => {
  const open = vi.fn()
  vi.stubGlobal('window', { open })

  const event = clickLink({ button: 1 })

  expect(open).not.toHaveBeenCalled()
  expect(event.preventDefault).not.toHaveBeenCalled()
})

test('a Ctrl-click on a plot link is left to the browser', () => {
  const open = vi.fn()
  vi.stubGlobal('window', { open })

  const event = clickLink({ ctrlKey: true })

  expect(open).not.toHaveBeenCalled()
  expect(event.preventDefault).not.toHaveBeenCalled()
})

test('an unnamed dashboard names its window, so a popup can raise it', () => {
  vi.stubGlobal('window', { name: '' })

  nameDashboardWindow()

  expect(window.name).toMatch(/^dashboard:[a-z0-9]+$/)
})

test('a popup turned into the dashboard drops its popup name, so its own new window for the plot opens apart', () => {
  vi.stubGlobal('window', {
    name: 'popup:/proposal/6996/plots/summary?x=run&y=n_pulses&window',
  })

  nameDashboardWindow()

  expect(window.name).toMatch(/^dashboard:[a-z0-9]+$/)
})

test('a dashboard keeps a window name another page gave it', () => {
  vi.stubGlobal('window', { name: 'results' })

  nameDashboardWindow()

  expect(window.name).toBe('results')
})

test('a popup takes the size it first loads at, off the one asked for', () => {
  vi.stubGlobal('window', {
    name: POPUP_NAME,
    innerWidth: 968,
    innerHeight: 659,
  })
  vi.stubGlobal('history', { length: 1 })
  vi.stubGlobal('performance', {
    getEntriesByType: () => [{ type: 'navigate' }],
  })

  expect(readOpeningSize()).toEqual({ width: 968, height: 659 })
})

test('a reloaded popup has no opening size, since it may have been resized', () => {
  vi.stubGlobal('window', {
    name: POPUP_NAME,
    innerWidth: 968,
    innerHeight: 659,
  })
  vi.stubGlobal('history', { length: 1 })
  vi.stubGlobal('performance', {
    getEntriesByType: () => [{ type: 'reload' }],
  })

  expect(readOpeningSize()).toBeUndefined()
})

test('a popup sent to its plot again from another page has no opening size, since it may have been resized', () => {
  vi.stubGlobal('window', {
    name: POPUP_NAME,
    innerWidth: 968,
    innerHeight: 659,
  })
  vi.stubGlobal('history', { length: 3 })
  vi.stubGlobal('performance', {
    getEntriesByType: () => [{ type: 'navigate' }],
  })

  expect(readOpeningSize()).toBeUndefined()
})

test('a tab has no opening size', () => {
  vi.stubGlobal('window', { name: '', innerWidth: 968, innerHeight: 659 })
  vi.stubGlobal('history', { length: 1 })
  vi.stubGlobal('performance', {
    getEntriesByType: () => [{ type: 'navigate' }],
  })

  expect(readOpeningSize()).toBeUndefined()
})

// The opening size Windows Chrome gave at 125 % scaling, and the size the app
// grew it to for a 1700 x 600 figure.
const APP_SIZES = [
  { width: 968, height: 659 },
  { width: 1740, height: 737 },
]

test('a popup at its opening size may grow', () => {
  vi.stubGlobal('window', {
    name: POPUP_NAME,
    innerWidth: 968,
    innerHeight: 659,
  })

  expect(popupMayGrow(APP_SIZES)).toBe(true)
})

test('a popup at the size the app grew it to may grow again, though Chromium grows it 1 px short', () => {
  vi.stubGlobal('window', {
    name: POPUP_NAME,
    innerWidth: 1740,
    innerHeight: 736,
  })

  expect(popupMayGrow(APP_SIZES)).toBe(true)
})

test('a popup resized by hand keeps its size', () => {
  vi.stubGlobal('window', {
    name: POPUP_NAME,
    innerWidth: 1000,
    innerHeight: 700,
  })

  expect(popupMayGrow(APP_SIZES)).toBe(false)
})

test('a tab at the opening size never resizes', () => {
  vi.stubGlobal('window', { name: '', innerWidth: 968, innerHeight: 659 })

  expect(popupMayGrow(APP_SIZES)).toBe(false)
})

// The app grows the popup from 1740 x 737 for a wider figure, 1840 px.
const GROW = {
  from: { width: 1740, height: 737 },
  to: { width: 1840, height: 737 },
}

test('a popup the screen caps short of the target grew', () => {
  vi.stubGlobal('window', { innerWidth: 1800, innerHeight: 737 })

  expect(grewToward(GROW)).toBe(true)
})

test('a popup shrunk by hand while the grow is pending did not grow', () => {
  vi.stubGlobal('window', { innerWidth: 1000, innerHeight: 700 })

  expect(grewToward(GROW)).toBe(false)
})

test('a popup grown by hand past the target did not grow toward it', () => {
  vi.stubGlobal('window', { innerWidth: 1840, innerHeight: 900 })

  expect(grewToward(GROW)).toBe(false)
})

// A 1366 x 768 screen right of a 1920 px one.
const SECOND_SCREEN = {
  availLeft: 1920,
  availTop: 0,
  availWidth: 1366,
  availHeight: 768,
}

test('a grow past the screen stops at its edge, from where the popup sits', () => {
  vi.stubGlobal('window', {
    screen: SECOND_SCREEN,
    screenX: 2020,
    screenY: 50,
    outerWidth: 970,
    outerHeight: 690,
  })

  expect(capToScreen({ width: 1750, height: 812 })).toEqual({
    width: 1266,
    height: 718,
  })
})

test('a grow that fits the screen keeps its size', () => {
  vi.stubGlobal('window', {
    screen: SECOND_SCREEN,
    screenX: 1920,
    screenY: 0,
    outerWidth: 970,
    outerHeight: 690,
  })

  expect(capToScreen({ width: 1000, height: 700 })).toEqual({
    width: 1000,
    height: 700,
  })
})

test('a popup dragged past the edge keeps its size on that side', () => {
  vi.stubGlobal('window', {
    screen: SECOND_SCREEN,
    screenX: 2700,
    screenY: 50,
    outerWidth: 970,
    outerHeight: 690,
  })

  expect(capToScreen({ width: 970, height: 812 })).toEqual({
    width: 970,
    height: 718,
  })
})
