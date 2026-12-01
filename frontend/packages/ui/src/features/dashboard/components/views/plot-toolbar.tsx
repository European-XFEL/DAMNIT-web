import type { MouseEvent } from 'react'
import { useHref, useLocation, useNavigate } from 'react-router'
import { IconExternalLink, IconLayoutDashboard } from '@tabler/icons-react'

import { useAppSelector } from '#src/app/store/hooks'
import ViewToolbar from '#src/components/toolbars/view-toolbar'
import { useIsMobile } from '#src/features/dashboard/hooks/use-is-mobile'
import { useIsPlotWindow } from '#src/features/dashboard/hooks/use-is-plot-window'
import { useOpenView } from '#src/features/dashboard/hooks/use-open-view'
import {
  askOpenerToShow,
  raiseOpener,
} from '#src/features/dashboard/utils/opener-messages'
import {
  plotWindowAddress,
  withoutWindowFlag,
} from '#src/features/plots/plot-address'
import type { PlotSpec } from '#src/types'
import { isPlainClick, isPopup, openPopup } from '#src/utils/popup'

import ToolbarLink from './toolbar-link'

type OpenInNewWindowProps = {
  plot: PlotSpec
}

// In the place the window keeps Open in dashboard, so the way out and the way
// back sit on the same spot. A view's plots sit one step up from it.
function OpenInNewWindow({ plot }: OpenInNewWindowProps) {
  return (
    <ToolbarLink
      to={`../plots/${plotWindowAddress(plot)}`}
      target="_blank"
      icon={IconExternalLink}
      onClick={openPopup}
    >
      Open in new window
    </ToolbarLink>
  )
}

function OpenInDashboard() {
  const { pathname, search } = useLocation()
  const to = { pathname, search: withoutWindowFlag(search) }
  const href = useHref(to)
  const navigate = useNavigate()

  const showInDashboard = async (event: MouseEvent<HTMLAnchorElement>) => {
    if (!isPlainClick(event)) {
      return
    }

    event.preventDefault()
    if (await askOpenerToShow(to)) {
      raiseOpener()
      window.close()
      return
    }

    if (window.open(href, '_blank')) {
      window.close()
      return
    }

    // A blocked tab leaves the click to the router, as a link in a tab.
    void navigate(to)
  }

  // A window opened as a tab keeps the plain link, which turns it into the
  // dashboard in place.
  const onClick = isPopup()
    ? (event: MouseEvent<HTMLAnchorElement>) => void showInDashboard(event)
    : undefined

  return (
    <ToolbarLink to={to} onClick={onClick} icon={IconLayoutDashboard}>
      Open in dashboard
    </ToolbarLink>
  )
}

function PlotToolbar() {
  const isPlotWindow = useIsPlotWindow()
  const isMobile = useIsMobile()
  const view = useOpenView()

  // Only a plot the crumbs name, never a broken link, and by the address the
  // table links to. Not on a phone, which has no second screen for the window.
  const plot = useAppSelector((state) =>
    view?.kind === 'plot' && view.id !== undefined
      ? state.plots.data[view.id]
      : undefined
  )

  return (
    <ViewToolbar>
      {isPlotWindow ? (
        <OpenInDashboard />
      ) : (
        plot !== undefined && !isMobile && <OpenInNewWindow plot={plot} />
      )}
    </ViewToolbar>
  )
}

export default PlotToolbar
