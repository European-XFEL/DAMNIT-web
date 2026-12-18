import type { Page } from '@playwright/test'

import { test, expect } from '#tests/integration/fixtures'
import {
  COMMENTED_RUN,
  xpcsWithComments,
} from '#tests/integration/examples/xpcs'
import {
  cellPoint,
  gridBox,
  gridCanvas,
  gridScroller,
  pixelColor,
  type Cell,
} from '@damnit-frontend/testing/playwright/grid'
import {
  activateCell,
  hoverCell,
  operationNameOf,
  selectedRunTab,
} from '@damnit-frontend/testing/playwright/table'
import { columnOf, openProposal } from '#tests/integration/support/example'

test.use({ example: xpcsWithComments })

type SaveCommentVariables = {
  run: { proposal: string; run: number }
  text: string
  previous: string
}

type MockEditsOptions = {
  editable: boolean
  // Null as when MyMdC cannot say whether the user may write.
  readOnlyForUser?: boolean | null
}

// Answers whether the proposal takes edits, and records each comment save,
// which the server takes as it comes.
async function mockEdits(
  page: Page,
  { editable, readOnlyForUser = false }: MockEditsOptions
) {
  const saves: SaveCommentVariables[] = []
  await page.route('**/graphql', (route) => {
    const { operationName, variables } = route.request().postDataJSON() as {
      operationName: string
      variables: SaveCommentVariables
    }
    if (operationName === 'EditableQuery') {
      return route.fulfill({
        json: { data: { editable, read_only_for_user: readOnlyForUser } },
      })
    }
    if (operationName === 'SaveComment') {
      saves.push(variables)
      return route.fulfill({
        json: { data: { save_comment: { saved: true, current: null } } },
      })
    }

    return route.fallback()
  })

  return saves
}

function editor(page: Page) {
  return page.locator('#portal textarea')
}

// Run 1's Comment cell, which holds COMMENT_TEXT.
function commentedCell(): Cell {
  return { col: columnOf(xpcsWithComments, 'comment'), row: 0 }
}

// The outline's gray.4 reads 206 in red, and a cell with no field over 240.
const FIELD_EDGE_RED = 225

// The left part of the cell, where the field's outline runs. Its left grid line
// sits before it.
async function fieldEdgeReds(page: Page) {
  const { x, y } = cellPoint(await gridBox(page), commentedCell())
  const left = x - 50
  const reds = []
  for (let offset = 2; offset <= 6; offset++) {
    const [red] = await pixelColor(gridCanvas(page), { x: left + offset, y })
    reds.push(red)
  }

  return reds
}

test('where the proposal takes no edits, double-clicking a comment opens the run', async ({
  page,
  example,
}) => {
  await mockEdits(page, { editable: false })
  const answered = page.waitForResponse(
    (response) => operationNameOf(response.request()) === 'EditableQuery'
  )
  await openProposal(page, example)
  await answered

  await activateCell(page, commentedCell())

  await expect(selectedRunTab(page)).toHaveText(`Run ${COMMENTED_RUN}`)
  await expect(editor(page)).toHaveCount(0)
})

test('while write access cannot be checked, a comment stays a field that opens nothing and says why', async ({
  page,
  example,
}) => {
  await mockEdits(page, { editable: true, readOnlyForUser: null })
  await openProposal(page, example)

  // Hover the comment
  await hoverCell(page, commentedCell())
  await expect(
    page.getByText('Unable to save: could not check write access.')
  ).toBeVisible()
  expect(Math.min(...(await fieldEdgeReds(page)))).toBeLessThan(FIELD_EDGE_RED)
  await expect(gridScroller(page)).not.toHaveCSS('cursor', 'text')

  // Activate it
  await activateCell(page, commentedCell())
  await expect(editor(page)).toHaveCount(0)
})
