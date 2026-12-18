import { test, expect } from '#tests/integration/fixtures'

// A lazy view's chunk that fails to load is the crash an open tab meets after a
// deploy. React Router logs no such error itself, so only onError reports it.
test('a view that fails to load shows the error page with Reload and logs it once', async ({
  page,
}) => {
  await page.route('**/table-view*', (route) => route.abort())
  const routeErrors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error' && message.text().startsWith('Route ')) {
      routeErrors.push(message.text())
    }
  })

  await page.goto('proposal/6996/table')

  await expect(
    page.getByRole('heading', { name: 'DAMNIT! Something went wrong.' })
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Reload' })).toBeVisible()
  await expect(page.getByText('Unexpected Application Error!')).toBeHidden()
  expect(routeErrors).toEqual([
    expect.stringContaining('/proposal/:proposal_number/table'),
  ])
})
