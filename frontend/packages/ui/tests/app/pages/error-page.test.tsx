import { RouterProvider, createMemoryRouter } from 'react-router'
import { expect, test } from 'vitest'

import ErrorPage from '#src/app/pages/error-page'
import { renderWithProviders } from '#tests/support/render'

function Crash(): never {
  throw new Error('boom')
}

test('a page that throws shows the error page with Reload and no message', async () => {
  const router = createMemoryRouter([
    {
      path: '/',
      ErrorBoundary: ErrorPage,
      children: [{ index: true, Component: Crash }],
    },
  ])

  const screen = await renderWithProviders(<RouterProvider router={router} />)

  await expect
    .element(
      screen.getByRole('heading', { name: 'DAMNIT! Something went wrong.' })
    )
    .toBeVisible()
  await expect
    .element(screen.getByRole('button', { name: 'Reload' }))
    .toBeVisible()
  await expect.element(screen.getByText('boom')).not.toBeInTheDocument()
})
