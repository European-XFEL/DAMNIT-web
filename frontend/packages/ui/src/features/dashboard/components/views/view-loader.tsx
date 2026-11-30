import type { ReactNode } from 'react'
import { Box } from '@mantine/core'

import CenteredLoader from '#src/components/feedback/centered-loader'
import ViewToolbar from '#src/components/toolbars/view-toolbar'

import PlotToolbar from './plot-toolbar'

type ViewLoaderProps = {
  toolbar?: ReactNode
}

// Every view draws the row, so the loader keeps its place when the view lands.
function ViewLoader({ toolbar = <ViewToolbar /> }: ViewLoaderProps) {
  return (
    <>
      {toolbar}
      <Box flex={1} mih={0}>
        <CenteredLoader />
      </Box>
    </>
  )
}

// A plot window's only way back sits in this row, so it shows before the plot.
export function PlotLoader() {
  return <ViewLoader toolbar={<PlotToolbar />} />
}

export default ViewLoader
