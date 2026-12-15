import { type RouteObject, createBrowserRouter } from 'react-router'

import { ErrorPage, RootRoute } from '@damnit-frontend/ui'

import { HomeRoute } from './routes'

const routes: RouteObject[] = [
  {
    path: '/',
    Component: RootRoute,
    ErrorBoundary: ErrorPage,
    children: [{ index: true, Component: HomeRoute }],
  },
]

export const router = createBrowserRouter(routes, {
  basename: import.meta.env.BASE_URL,
})
