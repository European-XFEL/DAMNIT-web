// Guards our glide-data-grid fix for verticalBorder after a horizontal scroll
// (patches/README.md). Drop the fix only once this passes without it.

import { type Locator, type Page } from '@playwright/test'

import { test, expect } from '#tests/integration/fixtures'
import { xpcsWithGroups } from '#tests/integration/examples/xpcs'
import {
  canScroll,
  cellPoint,
  COLUMN_WIDTH,
  gridBox,
  gridCanvas,
  gridScroller,
  groupHeaderPoint,
  headerCanvas,
  lineStrength,
  type Box,
  type Point,
} from '@damnit-frontend/testing/playwright/grid'
import {
  columnTitles,
  expectLeadingColumns,
} from '@damnit-frontend/testing/playwright/table'
import { columnOf, openProposal } from '#tests/integration/support/example'

// Glide scrolls in whole columns. One is enough for its visible positions to
// part from the source columns, and it puts Pulses, not an edge, at the freeze.
const SCROLL = COLUMN_WIDTH

// An edge line is 33 levels under the white cells, 26 under the group band;
// an inner line is 7, and no line is 0. Only an edge clears this.
const MIN_EDGE_STRENGTH = 18

const SAMPLE_COLUMN = columnOf(xpcsWithGroups, 'sample.type')

test.use({ example: xpcsWithGroups })

async function scrollHorizontally(page: Page) {
  await expect.poll(() => canScroll(page, 'horizontal')).toBe(true)
  const [pinned, , next] = await columnTitles(page)
  await gridScroller(page).evaluate((scroller: HTMLElement, left: number) => {
    scroller.scrollLeft = left
  }, SCROLL)
  // Glide draws the scroll before its mirror follows it, so until the mirror
  // has dropped the scrolled-out column a canvas read may see the old frame.
  await expectLeadingColumns(page, [pinned, next])
}

// A scroll shifts the old frame and draws only the new strip, which carries
// old lines along. A resize makes Glide draw the whole frame again.
async function redrawInFull(page: Page) {
  const size = page.viewportSize()
  if (!size) {
    throw new Error('the page has no viewport to resize')
  }
  // Glide sizes the canvas in the same call that draws it, so the width
  // coming back means the frame at the old size is drawn.
  const canvasWidth = () =>
    gridCanvas(page).evaluate((canvas: HTMLCanvasElement) => canvas.width)
  const width = await canvasWidth()

  await page.setViewportSize({ ...size, width: size.width + 1 })
  await expect.poll(canvasWidth).not.toBe(width)
  await page.setViewportSize(size)
  await expect.poll(canvasWidth).toBe(width)
}

type LeftLinePointOptions = { col: number }

// The line on the left of `col`, on the second row of an unscrolled grid.
function leftLinePoint(box: Box, { col }: LeftLinePointOptions): Point {
  const cell = cellPoint(box, { col, row: 1 })
  return { x: cell.x - COLUMN_WIDTH / 2, y: cell.y }
}

async function expectEdgeAt(canvas: Locator, point: Point) {
  await expect
    .poll(() => lineStrength(canvas, point))
    .toBeGreaterThan(MIN_EDGE_STRENGTH)
}

test('the pinned edge stays drawn while the grid scrolls horizontally', async ({
  page,
  example,
}) => {
  await openProposal(page, example)
  const box = await gridBox(page)
  await scrollHorizontally(page)

  // Run is the one pinned column, so the edge is on the left of column 2.
  const pinnedEdge = leftLinePoint(box, { col: 2 })
  await expectEdgeAt(gridCanvas(page), pinnedEdge)

  const inGroupBand = { ...pinnedEdge, y: groupHeaderPoint(box, 2).y }
  await expectEdgeAt(headerCanvas(page), inGroupBand)
})

test('a group edge stays on its column when a scrolled grid redraws', async ({
  page,
  example,
}) => {
  await openProposal(page, example)
  const box = await gridBox(page)
  await scrollHorizontally(page)
  await redrawInFull(page)

  const groupStart = leftLinePoint(box, { col: SAMPLE_COLUMN })
  const groupEdge = { ...groupStart, x: groupStart.x - SCROLL }
  await expectEdgeAt(gridCanvas(page), groupEdge)
})
