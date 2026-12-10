import { onTestFinished } from 'vitest'
import { page } from 'vitest/browser'

type ResizeViewportOptions = { width: number; height: number }

// Resizes for the current test only; the next one starts at Vitest's 414 x 896.
export async function resizeViewport({ width, height }: ResizeViewportOptions) {
  await page.viewport(width, height)
  onTestFinished(() => page.viewport(414, 896))
}
