import type { ClientOnErrorFunction } from 'react-router'

// React Router logs only errors thrown during render, so a failed lazy import or
// loader would reach the error page unseen. As RouterProvider's onError, this logs each.
export const logRouteError: ClientOnErrorFunction = (error, { pattern }) => {
  console.error(`Route ${pattern} failed:`, error)
}
