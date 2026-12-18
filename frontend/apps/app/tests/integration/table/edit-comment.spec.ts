import type { Page } from '@playwright/test'

import { test, expect } from '#tests/integration/fixtures'
import {
  COMMENTED_RUN,
  COMMENT_TEXT,
  XPCS,
  withRunValue,
  xpcsWithComments,
} from '#tests/integration/examples/xpcs'
import { fullMetadata } from '#tests/integration/mocks'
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
  cell,
  hoverCell,
  operationNameOf,
  selectRun,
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

test('a Ctrl-click selects a comment without opening it, so typing replaces its text', async ({
  page,
  example,
}) => {
  await mockEdits(page, { editable: true })
  await openProposal(page, example)
  await hoverCell(page, commentedCell())
  await expect(gridScroller(page)).toHaveCSS('cursor', 'text')

  await page.keyboard.down('ControlOrMeta')
  await page.mouse.down()
  await page.mouse.up()
  await page.keyboard.up('ControlOrMeta')
  // Glide focuses its canvas a frame after the click, so a key sent sooner
  // lands on the page.
  await expect(gridCanvas(page)).toBeFocused()
  // Glide opens its editor on the first key and takes the rest there.
  await page.keyboard.press('S')

  await expect(editor(page)).toHaveValue('S')
})

test('Backspace on one Ctrl-selected comment opens it without its last letter, the caret at its end', async ({
  page,
  example,
}) => {
  // Guards our Glide patch for Backspace on a text cell, which
  // patches/README.md explains.
  await mockEdits(page, { editable: true })
  await openProposal(page, example)
  await hoverCell(page, commentedCell())
  await expect(gridScroller(page)).toHaveCSS('cursor', 'text')
  await page.keyboard.down('ControlOrMeta')
  await page.mouse.down()
  await page.mouse.up()
  await page.keyboard.up('ControlOrMeta')
  await expect(gridCanvas(page)).toBeFocused()

  await page.keyboard.press('Backspace')

  const shortened = COMMENT_TEXT.slice(0, -1)
  await expect(editor(page)).toHaveValue(shortened)
  await expect(editor(page)).toHaveJSProperty(
    'selectionStart',
    shortened.length
  )
})

test.describe(() => {
  const SECOND_COMMENT = 'Detector warm'
  const secondRow = { ...commentedCell(), row: 1 }
  test.use({
    example: {
      ...xpcsWithComments,
      data: withRunValue(xpcsWithComments.data, {
        run: xpcsWithComments.meta.runs[1],
        name: 'comment',
        value: { dtype: 'string', value: SECOND_COMMENT },
      }),
    },
  })

  test('Delete over the whole table clears every comment as one save with one notice', async ({
    page,
    example,
  }) => {
    const saves = await mockEdits(page, { editable: true })
    await openProposal(page, example)
    await hoverCell(page, commentedCell())
    await expect(gridScroller(page)).toHaveCSS('cursor', 'text')

    await page.keyboard.down('ControlOrMeta')
    await page.mouse.down()
    await page.mouse.up()
    await page.keyboard.up('ControlOrMeta')
    await expect(gridCanvas(page)).toBeFocused()
    await page.keyboard.press('ControlOrMeta+A')
    await page.keyboard.press('Delete')

    await expect(
      page.getByText('The comment of 2 runs was replaced')
    ).toBeVisible()
    expect(saves).toEqual([
      expect.objectContaining({ text: '', previous: COMMENT_TEXT }),
      expect.objectContaining({ text: '', previous: SECOND_COMMENT }),
    ])
    await expect(cell(page, commentedCell())).toHaveText('')
    await expect(cell(page, secondRow)).toHaveText('')
  })

  test('Backspace on two Ctrl-selected comments clears both as one save with one notice', async ({
    page,
    example,
  }) => {
    const saves = await mockEdits(page, { editable: true })
    await openProposal(page, example)
    await hoverCell(page, commentedCell())
    await expect(gridScroller(page)).toHaveCSS('cursor', 'text')

    await page.keyboard.down('ControlOrMeta')
    await page.mouse.down()
    await page.mouse.up()
    await hoverCell(page, secondRow)
    await page.mouse.down()
    await page.mouse.up()
    await page.keyboard.up('ControlOrMeta')
    await expect(gridCanvas(page)).toBeFocused()
    await page.keyboard.press('Backspace')

    await expect(
      page.getByText('The comment of 2 runs was replaced')
    ).toBeVisible()
    expect(saves).toEqual([
      expect.objectContaining({ text: '', previous: COMMENT_TEXT }),
      expect.objectContaining({ text: '', previous: SECOND_COMMENT }),
    ])
    await expect(editor(page)).toHaveCount(0)
  })
})

test('a run pushed above an open comment editor leaves the save on the run being edited', async ({
  page,
  api,
  example,
}) => {
  const saves = await mockEdits(page, { editable: true })
  await openProposal(page, example)
  // Run 2's comment, which is empty, so no conflict could catch a wrong run.
  const edited = { ...commentedCell(), row: 1 }
  await hoverCell(page, { ...edited, waitForContent: false })
  await expect(gridScroller(page)).toHaveCSS('cursor', 'text')
  await page.mouse.down()
  await page.mouse.up()
  await expect(editor(page)).toBeVisible()

  // A new run lands at the top, so run 2 moves down a row under the editor.
  const inserted = XPCS.meta.runs[XPCS.meta.runs.length - 1] + 1
  api.pushLatestData({
    metadata: fullMetadata(example.meta, [inserted, ...XPCS.meta.runs]),
    runs: {
      [inserted]: {
        run: { dtype: 'number', value: inserted },
        n_trains: { dtype: 'number', value: 4242 },
      },
    },
  })
  await expect(
    cell(page, { col: columnOf(xpcsWithComments, 'run'), row: 0 })
  ).toHaveText(String(inserted))
  await page.keyboard.type('Sample moved')
  await page.keyboard.press('Enter')

  await expect
    .poll(() => saves)
    .toEqual([
      expect.objectContaining({
        run: expect.objectContaining({ run: XPCS.meta.runs[1] }),
        text: 'Sample moved',
        previous: '',
      }),
    ])
})

test('with a run open, a click on a comment moves the run panel to its run and opens the comment', async ({
  page,
  example,
}) => {
  await mockEdits(page, { editable: true })
  await openProposal(page, example)
  await selectRun(page, { row: 2 })
  await expect(selectedRunTab(page)).toHaveText(`Run ${XPCS.meta.runs[2]}`)

  const { x, y } = cellPoint(await gridBox(page), commentedCell())
  await page.mouse.click(x, y)

  await expect(selectedRunTab(page)).toHaveText(`Run ${COMMENTED_RUN}`)
  await expect(editor(page)).toHaveValue(COMMENT_TEXT)
})

test('with a run open, an arrow key onto a comment moves the run panel to its run', async ({
  page,
  example,
}) => {
  await mockEdits(page, { editable: true })
  await openProposal(page, example)
  const { x, y } = cellPoint(await gridBox(page), commentedCell())
  await selectRun(page, { row: 1 })
  await page.mouse.click(x, y)
  await expect(selectedRunTab(page)).toHaveText(`Run ${COMMENTED_RUN}`)
  // The click opened the comment; Esc leaves its cell selected.
  await page.keyboard.press('Escape')
  await expect(editor(page)).toHaveCount(0)

  await page.keyboard.press('ArrowDown')

  await expect(selectedRunTab(page)).toHaveText(`Run ${XPCS.meta.runs[1]}`)
  await expect(editor(page)).toHaveCount(0)
})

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

test('a comment draws as a field only where the proposal takes edits', async ({
  context,
  example,
}) => {
  // A proposal that takes edits
  const editable = await context.newPage()
  await mockEdits(editable, { editable: true })
  await openProposal(editable, example)
  await hoverCell(editable, commentedCell())
  await expect(gridScroller(editable)).toHaveCSS('cursor', 'text')

  expect(Math.min(...(await fieldEdgeReds(editable)))).toBeLessThan(
    FIELD_EDGE_RED
  )
  await editable.close()

  // A read-only one
  const readOnly = await context.newPage()
  await mockEdits(readOnly, { editable: false })
  const answered = readOnly.waitForResponse(
    (response) => operationNameOf(response.request()) === 'EditableQuery'
  )
  await openProposal(readOnly, example)
  await answered
  await expect(cell(readOnly, commentedCell())).toHaveText(COMMENT_TEXT)

  expect(Math.min(...(await fieldEdgeReds(readOnly)))).toBeGreaterThan(
    FIELD_EDGE_RED
  )
})

test('the status bar says read-only only where the proposal takes no edits', async ({
  context,
  example,
}) => {
  const readOnlyItem = (page: Page) =>
    page.getByRole('contentinfo').getByRole('img', { name: 'Read-only' })

  // A read-only proposal
  const readOnly = await context.newPage()
  await mockEdits(readOnly, { editable: false })
  await openProposal(readOnly, example)

  await expect(readOnlyItem(readOnly)).toBeVisible()
  await readOnly.close()

  // One that takes edits
  const editable = await context.newPage()
  await mockEdits(editable, { editable: true })
  await openProposal(editable, example)
  await hoverCell(editable, commentedCell())
  await expect(gridScroller(editable)).toHaveCSS('cursor', 'text')

  await expect(readOnlyItem(editable)).toHaveCount(0)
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
