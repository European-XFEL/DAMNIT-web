import { test, expect } from '@damnit-frontend/testing/playwright/production'
import { gridScroller } from '@damnit-frontend/testing/playwright/grid'
import { cell, hoverCell } from '@damnit-frontend/testing/playwright/table'
import {
  columnOfTitle,
  openMockProposal,
  RUNS,
} from '#tests/e2e/support/real-api'

test("a comment typed into its cell is saved into the proposal's database", async ({
  page,
}) => {
  await openMockProposal(page)
  const comment = {
    col: await columnOfTitle(page, 'Comment'),
    row: RUNS.indexOf(2),
  }
  // The text cursor shows once the API has said the proposal takes edits.
  await hoverCell(page, { ...comment, waitForContent: false })
  await expect(gridScroller(page)).toHaveCSS('cursor', 'text')
  await page.mouse.down()
  await page.mouse.up()
  await expect(page.locator('#portal textarea')).toBeVisible()
  await page.keyboard.type('Beam dumped')
  await page.keyboard.press('Enter')
  await expect(cell(page, comment)).toHaveText('Beam dumped')

  // A reload reads it back from the database rather than the cache.
  await page.reload()

  await expect(cell(page, comment)).toHaveText('Beam dumped')
})
