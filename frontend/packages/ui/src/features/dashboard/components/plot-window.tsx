import type { ReactNode } from 'react'
import { AppShell, VisuallyHidden } from '@mantine/core'

import Logo from '#src/components/headers/logo'
import StatusBar from '#src/components/statuses/status-bar'
import { ViewStatusProvider } from '#src/components/statuses/view-status'
import {
  PLOT_WINDOW_FOOTER_HEIGHT,
  PLOT_WINDOW_HEADER_HEIGHT,
} from '#src/features/dashboard/dashboard.constants'
import { useIsMobile } from '#src/features/dashboard/hooks/use-is-mobile'

import classes from './plot-window.module.css'
import PageTitle from './page-title'
import PendingBar from './pending-bar'
import ViewCrumbs from './view-crumbs'
import LiveUpdatesItem from './status/live-updates-item'

type PlotWindowProps = {
  main: ReactNode
  identity: ReactNode
  heading: string
  homeTo: string
  loading: boolean
  pending: boolean
}

function PlotWindow({
  main,
  identity,
  heading,
  homeTo,
  loading,
  pending,
}: PlotWindowProps) {
  const isMobile = useIsMobile()

  return (
    <AppShell
      style={{ '--app-shell-border-color': 'var(--mantine-color-gray-2)' }}
      header={{ height: PLOT_WINDOW_HEADER_HEIGHT }}
      footer={{ height: PLOT_WINDOW_FOOTER_HEIGHT }}
    >
      <AppShell.Header bg="gray.1">
        <div className={classes.band}>
          <div className={classes.logoCell}>
            <Logo linkTo={homeTo} compact={isMobile} />
          </div>
          <div className={classes.crumbRow}>
            <ViewCrumbs identity={identity} />
          </div>
        </div>
      </AppShell.Header>
      <ViewStatusProvider>
        <AppShell.Main
          className={classes.main}
          aria-busy={loading || undefined}
        >
          <VisuallyHidden component="h1">{heading}</VisuallyHidden>
          <PageTitle heading={heading} />
          <div className={classes.view}>
            {pending && <PendingBar />}
            {main}
          </div>
        </AppShell.Main>
        <AppShell.Footer aria-label="Status bar">
          <StatusBar>
            <LiveUpdatesItem />
          </StatusBar>
        </AppShell.Footer>
      </ViewStatusProvider>
    </AppShell>
  )
}

export default PlotWindow
