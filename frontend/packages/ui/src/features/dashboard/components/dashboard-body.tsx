import { useRef, type ReactNode } from 'react'
import { Box } from '@mantine/core'

import { useDetailsVariable } from '#src/features/table/hooks/use-details-variable'
import { useSelectedRun } from '#src/features/table/hooks/use-selected-run'
import { useAppSelector } from '#src/app/store/hooks'
import { selectMobileNavOpened } from '#src/features/dashboard/stores/dashboard.selectors'
import DashboardAside from '#src/features/dashboard/components/aside/dashboard-aside'
import { useOpenView } from '#src/features/dashboard/hooks/use-open-view'
import { useReloadSelectedRun } from '#src/features/dashboard/hooks/use-reload-selected-run'

import classes from './dashboard-body.module.css'
import PendingBar from './pending-bar'

type DashboardBodyProps = {
  main: ReactNode
  pending: boolean
}

// The view and the aside beside it, apart from the shell so a run change
// re-renders them and not the header and nav.
function DashboardBody({ main, pending }: DashboardBodyProps) {
  const mobileNavOpened = useAppSelector(selectMobileNavOpened)
  const onTable = useOpenView()?.kind === 'table'
  const proposal = useAppSelector((state) => state.metadata.proposal.value)
  const selectedRun = useSelectedRun()
  const detailsVariable = useDetailsVariable()
  useReloadSelectedRun({ proposal, run: selectedRun })
  const viewRef = useRef<HTMLDivElement>(null)

  return (
    <Box className={classes.body} mod={{ covered: mobileNavOpened }}>
      <Box
        ref={viewRef}
        className={classes.view}
        mod={{
          covered: onTable && (selectedRun != null || detailsVariable != null),
        }}
      >
        {pending && <PendingBar />}
        {main}
      </Box>
      <DashboardAside viewRef={viewRef} onTable={onTable} />
    </Box>
  )
}

export default DashboardBody
