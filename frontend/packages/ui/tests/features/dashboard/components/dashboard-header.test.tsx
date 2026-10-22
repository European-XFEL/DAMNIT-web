import { expect, test } from 'vitest'

import { setupStore, type AppStore } from '#src/app/store/store'
import DashboardHeader from '#src/features/dashboard/components/dashboard-header'
import ProposalIdentity from '#src/features/dashboard/components/proposal-identity'
import { addPlot } from '#src/features/plots/plots.slice'
import { renderInDashboard } from '#tests/support/dashboard-router'
import { resizeViewport } from '#tests/support/viewport'

// The real identity, so the row is the one the app draws.
async function renderHeader(store: AppStore, { url }: { url?: string } = {}) {
  return renderInDashboard(
    <DashboardHeader
      identity={
        <ProposalIdentity
          instrument="MID"
          label="p6996"
          detail="Christian Gutt"
        />
      }
      homeTo="/home"
    />,
    { store, url }
  )
}

// The plot's own toolbar offers it, so the band keeps room for the crumbs.
test('the band offers no Open in new window beside a plot on show', async () => {
  await resizeViewport({ width: 1024, height: 768 })
  const store = setupStore()
  store.dispatch(
    addPlot({
      variables: ['run', 'n_trains'],
      runs: ['1', '2', '3'],
      source: 'summary',
      name: 'Trains vs. Run',
    })
  )
  const { screen } = await renderHeader(store, {
    url: '/proposal/6996/plots/summary?x=run&y=n_trains&runs=1-3',
  })

  await expect
    .element(screen.getByText(/^Trains vs. Run/))
    .toHaveAttribute('aria-current', 'page')
  await expect
    .element(screen.getByRole('link', { name: 'Open in new window' }))
    .not.toBeInTheDocument()
})

test('the toggle folds the nav to the rail and back', async () => {
  // The toggle only shows from the `sm` breakpoint up.
  await resizeViewport({ width: 1024, height: 768 })
  const store = setupStore()
  const { screen } = await renderHeader(store)

  // Collapse
  await screen.getByRole('button', { name: 'Collapse navigation' }).click()
  await expect
    .element(screen.getByRole('button', { name: 'Expand navigation' }))
    .toBeVisible()

  // Expand
  await screen.getByRole('button', { name: 'Expand navigation' }).click()
  await expect
    .element(screen.getByRole('button', { name: 'Collapse navigation' }))
    .toBeVisible()
})
