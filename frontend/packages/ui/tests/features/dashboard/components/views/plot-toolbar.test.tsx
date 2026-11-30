import { expect, test } from 'vitest'

import { setupStore } from '#src/app/store/store'
import ProposalIdentity from '#src/features/dashboard/components/proposal-identity'
import ViewCrumbs from '#src/features/dashboard/components/view-crumbs'
import PlotToolbar from '#src/features/dashboard/components/views/plot-toolbar'
import { addPlot } from '#src/features/plots/plots.slice'
import { renderInDashboard } from '#tests/support/dashboard-router'
import { resizeViewport } from '#tests/support/viewport'

// The crumbs show which view the router is on before a check that the button
// is gone.
test('Open in new window shows only beside a plot the crumbs name, and not on a phone', async () => {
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
  const { screen, router } = await renderInDashboard(
    <ViewCrumbs
      identity={<ProposalIdentity instrument="MID" label="p6996" />}
    />,
    {
      store,
      url: '/proposal/6996/plots/summary?x=run&y=n_trains&runs=1-3',
      plotView: <PlotToolbar />,
    }
  )
  const openInNewWindow = screen.getByRole('link', {
    name: 'Open in new window',
  })

  // A plot on show
  await expect
    .element(openInNewWindow)
    .toHaveAttribute(
      'href',
      '/proposal/6996/plots/summary?x=run&y=n_trains&runs=1-3&window'
    )
  await expect.element(openInNewWindow).toHaveAttribute('target', '_blank')

  // A link to a plot that was never drawn, whose crumbs end at the group
  await router.navigate('/proposal/6996/plots/summary?x=run&y=n_pulses')
  await expect
    .element(screen.getByText('Plots'))
    .toHaveAttribute('aria-current', 'page')
  await expect.element(openInNewWindow).not.toBeInTheDocument()

  // The plot again by a link in another order, which gets the same popup
  await router.navigate(
    '/proposal/6996/plots/summary?y=n_trains&runs=1,2,3&x=run'
  )
  await expect
    .element(openInNewWindow)
    .toHaveAttribute(
      'href',
      '/proposal/6996/plots/summary?x=run&y=n_trains&runs=1-3&window'
    )

  // On a phone
  await resizeViewport({ width: 414, height: 896 })
  await expect.element(openInNewWindow).not.toBeInTheDocument()
})
