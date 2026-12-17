import { test, expect } from '@damnit-frontend/testing/playwright/production'

test('an unknown address shows the not-found page and returns home', async ({
  page,
}) => {
  // Land on the not-found page
  await page.goto('#/no-such-page')
  await expect(
    page.getByRole('heading', { name: 'DAMNIT! Page not found.' })
  ).toBeVisible()

  // Return home
  await page.getByRole('button', { name: 'Return home' }).click()
  await expect(page).toHaveURL(/\/demo\/#\/$/)
})
