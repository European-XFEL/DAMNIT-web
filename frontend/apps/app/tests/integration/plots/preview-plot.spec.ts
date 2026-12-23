import type { Page, Request } from '@playwright/test'

import { test, expect } from '#tests/integration/fixtures'
import {
  IMAGE_CELL,
  XPCS,
  xpcsWithGuest,
  type Example,
} from '#tests/integration/examples/xpcs'
import { fullMetadata, type MockApi } from '#tests/integration/mocks'
import { WIDE_VIEWPORT } from '@damnit-frontend/testing/playwright/grid'
import {
  operationNameOf,
  waitForCellLoaded,
} from '@damnit-frontend/testing/playwright/table'
import {
  columnOf,
  openProposal,
  titleOf,
} from '#tests/integration/support/example'
import { statusBar } from '@damnit-frontend/testing/playwright/dashboard'
import {
  openPreviewPlot,
  plotFigure,
  plotEntry,
  selectCells,
} from '@damnit-frontend/testing/playwright/plots'

// The mock computed run 1 at 22:13:20 UTC on 14 November 2023, more than a
// week ago, so the bar shows its date.
test.use({ viewport: WIDE_VIEWPORT, timezoneId: 'UTC' })

// Variables chosen for the dtype of their *preview* data, which differs from
// the scalar shown in the table cell. One per render branch:
const LINE_VAR = 'xgm_intensity' // 1-D array -> line plot
const SCALAR_VAR = 'n_trains' // scalar number -> "unable to display" notice
const IMAGE_VAR = 'xpcs_g2_plot' // image -> plain <img>

// Run 1 is computed again to the same preview data, and a push says so.
function recomputeRun1(api: MockApi, example: Example) {
  const run1 = example.data.find((run) => run.variables.run.value === 1)!
  const change = {
    1: {
      [LINE_VAR]: {
        ...run1.variables[LINE_VAR],
        computed_at: Date.UTC(2023, 11, 1, 9, 30),
      },
    },
  }
  api.editRuns(change)
  api.pushLatestData({
    metadata: fullMetadata(example.meta, example.meta.runs),
    runs: change,
  })
}

const isPreviewQuery = (request: Request) =>
  operationNameOf(request) === 'PreviewDataQuery'

type OpenOutdatedPreviewOptions = { api: MockApi; example: Example }

// Opens run 1's preview, computed again once its data is drawn.
async function openOutdatedPreview(
  page: Page,
  { api, example }: OpenOutdatedPreviewOptions
) {
  await openProposal(page, example)
  await openPreviewPlot(page, {
    col: columnOf(example, LINE_VAR),
    row: 0,
  })
  await expect(
    statusBar(page).getByText('Computed: 14 November 2023')
  ).toBeVisible()

  recomputeRun1(api, example)

  const item = statusBar(page).getByRole('button', {
    name: 'Computed: 14 November 2023. Reload',
  })
  await expect(item).toBeVisible()

  return item
}

test('right-clicking a cell and choosing "Plot: preview" plots its preview data', async ({
  page,
  example,
}) => {
  await openProposal(page, example)

  await openPreviewPlot(page, {
    col: columnOf(example, LINE_VAR),
    row: 0,
  })

  await expect(plotEntry(page, titleOf(example, LINE_VAR))).toBeVisible()
  await expect(plotFigure(page)).toBeVisible()
})

test('a preview plot says when the data it draws was computed', async ({
  page,
  example,
}) => {
  await openProposal(page, example)

  await openPreviewPlot(page, {
    col: columnOf(example, LINE_VAR),
    row: 0,
  })

  // The status bar shows the date.
  const computed = statusBar(page).getByText('Computed: 14 November 2023')
  await expect(computed).toBeVisible()

  // Its tooltip shows the time too.
  await computed.hover()
  await expect(page.getByRole('tooltip')).toHaveText(
    'Computed 14 November 2023 at 22:13:20'
  )
})

test('selecting cells from two runs plots both in one figure', async ({
  page,
  example,
}) => {
  await openProposal(page, example)

  const col = columnOf(example, LINE_VAR)
  // Ctrl-click builds the run range; right-clicking a selected cell plots it.
  await selectCells(page, {
    cells: [
      { col, row: 0 },
      { col, row: 1 },
    ],
  })
  await openPreviewPlot(page, { col, row: 1 })

  const entry = plotEntry(page, titleOf(example, LINE_VAR))
  await expect(entry).toBeVisible()
  await expect(entry).toContainText('Runs 1-2')
  await expect(plotFigure(page)).toHaveCount(1)
  await expect(plotFigure(page).locator('.scatterlayer .trace')).toHaveCount(2)
})

type PreviewRequestBody = { variables: { ids: unknown } }

test.describe("a guest proposal's run", () => {
  test.use({ example: xpcsWithGuest })

  test("Plot: preview on a guest proposal's row plots that run, not the open proposal's run of the same number", async ({
    page,
    example,
  }) => {
    await openProposal(page, example)
    // The guest's row comes after the open proposal's own runs, and has no menu
    // until its page lands
    const row = example.meta.runs.length
    await waitForCellLoaded(page, { col: IMAGE_CELL.col, row })
    const metaRequest = page.waitForRequest(
      (request) => operationNameOf(request) === 'PreviewMetaQuery'
    )

    await openPreviewPlot(page, { col: columnOf(example, LINE_VAR), row })

    await expect(page).toHaveURL(
      /\/plots\/preview\?variable=xgm_intensity&runs=900485:1$/
    )
    // The guest's run shows run 1's preview files, so only the request tells
    // which run the plot asked for
    const { variables } = (
      await metaRequest
    ).postDataJSON() as PreviewRequestBody
    expect(variables.ids).toEqual([{ proposal: '900485', run: 1 }])
  })
})

test('right-clicking a scalar cell shows the unable-to-display notice', async ({
  page,
  example,
}) => {
  await openProposal(page, example)

  // The preview value equals the scalar the table already shows for run 1.
  const scalarValue = XPCS.data[0].variables[SCALAR_VAR].value

  await openPreviewPlot(page, {
    col: columnOf(example, SCALAR_VAR),
    row: 0,
  })

  await expect(plotEntry(page, titleOf(example, SCALAR_VAR))).toBeVisible()
  await expect(page.getByText('Unable to display the plot')).toBeVisible()
  await expect(page.getByText(/scalar/)).toContainText(String(scalarValue))
})

test('right-clicking an image cell renders the picture instead of a figure', async ({
  page,
  example,
}) => {
  await openProposal(page, example)

  await openPreviewPlot(page, {
    col: columnOf(example, IMAGE_VAR),
    row: 0,
  })

  await expect(plotEntry(page, titleOf(example, IMAGE_VAR))).toBeVisible()
  await expect(page.locator('img[src^="data:image/png"]')).toBeVisible()
  await expect(plotFigure(page)).toHaveCount(0)
})

test('a preview plot names a run it draws that was computed again', async ({
  page,
  api,
  example,
}) => {
  const item = await openOutdatedPreview(page, { api, example })

  await item.hover()

  await expect(page.getByRole('dialog')).toContainText(
    'Computed 14 November 2023 at 22:13:20Run 1 has newer data.'
  )
})

test('a click on an outdated preview plot item reloads its data', async ({
  page,
  api,
  example,
}) => {
  const item = await openOutdatedPreview(page, { api, example })
  const reloaded = page.waitForRequest(isPreviewQuery)

  await item.click()

  await reloaded
  await expect(
    statusBar(page).getByText('Computed: 1 December 2023')
  ).toBeVisible()
  await expect(
    statusBar(page).getByRole('button', { name: /^Computed/ })
  ).toHaveCount(0)
})

test('Reload in an outdated preview plot bubble reloads its data', async ({
  page,
  api,
  example,
}) => {
  const item = await openOutdatedPreview(page, { api, example })
  await item.hover()
  const reloaded = page.waitForRequest(isPreviewQuery)

  await page.getByRole('button', { name: 'Reload', exact: true }).click()

  await reloaded
  await expect(
    statusBar(page).getByText('Computed: 1 December 2023')
  ).toBeVisible()
  await expect(
    statusBar(page).getByRole('button', { name: /^Computed/ })
  ).toHaveCount(0)
})
