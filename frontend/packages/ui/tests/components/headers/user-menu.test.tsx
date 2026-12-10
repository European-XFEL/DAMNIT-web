import { expect, test } from 'vitest'

import { UserMenu } from '#src/components/headers/user-menu'
import { renderWithProviders } from '#tests/support/render'
import { resizeViewport } from '#tests/support/viewport'

// The browser project defines the build's version as 0.3.1, and the header's
// button hides on a phone-wide screen.

test('the menu names the build version', async () => {
  await resizeViewport({ width: 1024, height: 768 })
  const screen = await renderWithProviders(
    <UserMenu userName="Ada Lovelace" onLogout={() => {}} />
  )

  await screen.getByRole('button', { name: 'Ada Lovelace' }).click()

  await expect.element(screen.getByText('DAMNIT-web 0.3.1')).toBeVisible()
})

test('the feedback mail subject names the build version', async () => {
  await resizeViewport({ width: 1024, height: 768 })
  const screen = await renderWithProviders(
    <UserMenu userName="Ada Lovelace" onLogout={() => {}} />
  )

  await screen.getByRole('button', { name: 'Ada Lovelace' }).click()

  await expect
    .element(screen.getByRole('menuitem', { name: 'Send feedback' }))
    .toHaveAttribute(
      'href',
      'mailto:da@xfel.eu?subject=DAMNIT-web%200.3.1%20feedback'
    )
})
