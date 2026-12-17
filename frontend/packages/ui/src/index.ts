// Providers
export { Providers } from './app/providers'
export { ThemeProvider } from './app/theme-provider'

// Components
export { default as Header } from './components/headers/header'
export { default as Logo } from './components/headers/logo'
export { UserMenu } from './components/headers/user-menu'
export { default as SiteFooter } from './components/footers/site-footer'
export { default as InstrumentBadge } from './components/badges/instrument-badge'
export { default as SectionHeading } from './components/headings/section-heading'

// Features
export { default as Dashboard } from './features/dashboard/dashboard'
export { default as DashboardShell } from './features/dashboard/components/dashboard-shell'
export { dashboardViewRoutes } from './features/dashboard/dashboard.routes'
export { default as ProposalIdentity } from './features/dashboard/components/proposal-identity'
export { default as ErrorPage } from './app/pages/error-page'
export { default as HeroPage } from './app/pages/hero-page'
export { default as HomePage } from './app/pages/home-page'
export { default as LoggedOutPage } from './app/pages/logged-out-page'
export { default as NotFoundPage } from './app/pages/not-found-page'
export { default as Proposals } from './features/proposals/proposals'

// Auth
export {
  selectAvailableProposals,
  selectUserFullName,
} from './features/auth/auth.slice'

// Store
export { resetProposal } from './app/store/actions'
export { useAppDispatch, useAppSelector } from './app/store/hooks'

// Routes
export { default as LoginRoute } from './app/routes/login-route'
export { default as LogoutRoute } from './app/routes/logout-route'
export { default as PrivateRoute } from './app/routes/private-route'
export { default as RootRoute } from './app/routes/root-route'

// Data
export { default as useProposal } from './data/use-proposal'
export { setMetadata, setProposalPending } from './data/metadata/metadata.slice'

// Utilities
export { formatUrl } from './utils/format'
export { logRouteError } from './utils/route-errors'

// Constants
export { BASE_URL } from './constants'
