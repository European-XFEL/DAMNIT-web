import { useState, type KeyboardEvent, type RefObject } from 'react'
import { CloseButton, Tabs, rem } from '@mantine/core'
import { IconX } from '@tabler/icons-react'

import type { RunId, Variable } from '#src/data/table/table-data.types'
import { getVariableTitle } from '#src/data/table/table-data.transforms'
import { useDetailsVariable } from '#src/features/table/hooks/use-details-variable'
import { useSelectedRun } from '#src/features/table/hooks/use-selected-run'
import { selectOpenVariable } from '#src/features/table/stores/table.selectors'
import { selectionCleared } from '#src/features/table/stores/table.slice'
import { useAppDispatch, useAppSelector } from '#src/app/store/hooks'
import { useAsideFocus } from '#src/features/dashboard/hooks/use-aside-focus'

import classes from './dashboard-aside.module.css'
import RunDetails from './run-details'
import VariableDetails from './variable-details'

type DashboardAsideProps = {
  viewRef: RefObject<HTMLDivElement>
  onTable: boolean
}

const TABS_CLASS_NAMES = {
  root: classes.tabs,
  list: classes.head,
  tab: classes.tab,
  tabLabel: classes.tabLabel,
  panel: classes.panel,
}

type GetTabOptions = {
  run: RunId | undefined
  openVariable: string | null
  detailsVariable: Variable | undefined
}

function getTab({ run, openVariable, detailsVariable }: GetTabOptions) {
  if (detailsVariable) {
    const title = getVariableTitle(detailsVariable)
    return {
      name: 'Variable',
      value: 'column',
      label: title,
      closeLabel: `Close variable ${title}`,
      body: <VariableDetails variable={detailsVariable} />,
    }
  }

  if (run) {
    return {
      name: 'Run',
      value: 'run',
      label: `Run ${run.run}`,
      closeLabel: `Close run ${run.run}`,
      body: <RunDetails run={run} variable={openVariable} />,
    }
  }

  return null
}

// No open state of its own: the aside shows the run or the column the table
// has open, so it opens and closes with them. The slice never opens both.
function DashboardAside({ viewRef, onTable }: DashboardAsideProps) {
  const dispatch = useAppDispatch()
  const selectedRun = useSelectedRun()
  const openVariable = useAppSelector(selectOpenVariable)
  const detailsVariable = useDetailsVariable()
  const opened = selectedRun != null || detailsVariable != null
  const { asideRef, closeRef } = useAsideFocus({ viewRef, opened, onTable })

  // Closing clears the selection before the panel has slid away, so it keeps
  // drawing what it last showed.
  const [shown, setShown] = useState({
    run: selectedRun,
    openVariable,
    detailsVariable,
  })
  if (
    opened &&
    (selectedRun !== shown.run ||
      openVariable !== shown.openVariable ||
      detailsVariable !== shown.detailsVariable)
  ) {
    setShown({ run: selectedRun, openVariable, detailsVariable })
  }

  const close = () => {
    dispatch(selectionCleared())
  }

  // Escape closes the panel from inside it as it does from the grid.
  const handleKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === 'Escape' && !event.defaultPrevented) {
      close()
    }
  }

  const tab = getTab(shown)

  return (
    <aside
      ref={asideRef}
      aria-label={tab?.name}
      className={classes.aside}
      data-opened={opened || undefined}
      data-off-table={!onTable || undefined}
      onKeyDown={handleKeyDown}
    >
      {tab != null && (
        <Tabs
          value={tab.value}
          radius="lg"
          color="indigo"
          classNames={TABS_CLASS_NAMES}
        >
          <Tabs.List>
            <Tabs.Tab value={tab.value}>{tab.label}</Tabs.Tab>
            <CloseButton
              ref={closeRef}
              size="sm"
              icon={
                <IconX
                  style={{ width: rem(16), height: rem(16) }}
                  stroke={1.5}
                />
              }
              ml="auto"
              className={classes.close}
              aria-label={tab.closeLabel}
              onClick={close}
            />
          </Tabs.List>
          <Tabs.Panel value={tab.value} pt="xs">
            {tab.body}
          </Tabs.Panel>
        </Tabs>
      )}
    </aside>
  )
}

export default DashboardAside
