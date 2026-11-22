import { clamp } from 'lodash-es'

export const getDynamicHeight = (height: number) => {
  const yScale = 20
  const minHeight = 400
  const maxHeight = 720

  return clamp(height * yScale, minHeight, maxHeight)
}
