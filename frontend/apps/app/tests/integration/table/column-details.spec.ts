import type { Page } from '@playwright/test'

import { test, expect } from '#tests/integration/fixtures'
import {
  clickHeader,
  selectRun,
  selectedRunTab,
} from '@damnit-frontend/testing/playwright/table'
import {
  columnOf,
  openVariableDetails,
  openProposal,
  titleOf,
} from '#tests/integration/support/example'

function variablePanel(page: Page) {
  return page.getByRole('complementary', { name: 'Variable' })
}

test('Variable details shows the name, the tags and the description with its line breaks', async ({
  page,
  example,
}) => {
  await openProposal(page, example)

  await openVariableDetails(page, { example, name: 'xgm_intensity' })

  const panel = variablePanel(page)
  await expect(
    panel.getByRole('tab', { name: titleOf(example, 'xgm_intensity') })
  ).toBeVisible()
  await expect(panel.getByText('xgm_intensity', { exact: true })).toBeVisible()
  await expect(panel.getByText('Beam properties')).toBeVisible()
  // innerText keeps the line breaks that toHaveText would fold into spaces.
  await expect(panel.getByText(/^Pulse energy measured/)).toHaveJSProperty(
    'innerText',
    example.meta.variables.xgm_intensity.description
  )
})

test('Escape closes Variable details opened from the header menu', async ({
  page,
  example,
}) => {
  await openProposal(page, example)
  await openVariableDetails(page, { example, name: 'xgm_intensity' })
  await expect(variablePanel(page)).toBeVisible()

  await page.keyboard.press('Escape')

  await expect(variablePanel(page)).toBeHidden()
})

test('a plain click on another header moves the open variable there', async ({
  page,
  example,
}) => {
  await openProposal(page, example)
  await openVariableDetails(page, { example, name: 'xgm_intensity' })
  await expect(variablePanel(page)).toBeVisible()

  await clickHeader(page, { col: columnOf(example, 'n_pulses') })

  const panel = variablePanel(page)
  await expect(
    panel.getByRole('tab', { name: titleOf(example, 'n_pulses') })
  ).toBeVisible()
  await expect(panel.getByText('No description')).toBeVisible()
})

test('Variable details replaces the open run, and a row marker brings a run back', async ({
  page,
  example,
}) => {
  await openProposal(page, example)
  await selectRun(page, { row: 0 })
  await expect(selectedRunTab(page)).toHaveText('Run 1')

  // Open the variable over the run
  await openVariableDetails(page, { example, name: 'n_trains' })
  await expect(
    variablePanel(page).getByRole('tab', {
      name: titleOf(example, 'n_trains'),
    })
  ).toBeVisible()
  await expect(selectedRunTab(page)).toHaveCount(0)

  // Select another run
  await selectRun(page, { row: 1 })
  await expect(selectedRunTab(page)).toHaveText('Run 2')
})
