import { useMemo } from 'react'

import { useAppSelector } from '#src/app/store/hooks'
import { formatRunsSubtitle } from '#src/utils/format'

export function usePlotEntries() {
  const plots = useAppSelector((state) => state.plots.data)
  const proposal = useAppSelector((state) => state.metadata.proposal.value)

  return useMemo(
    () =>
      Object.entries(plots).map(([id, plot]) => {
        const subtitle = formatRunsSubtitle(plot.runs, proposal)
        return {
          id,
          kind: plot.source,
          name: plot.name,
          subtitle,
          // The kind shows as an icon only, so the accessible name spells it out.
          label: `${plot.name}, ${plot.source} plot, ${subtitle}`,
        }
      }),
    [plots, proposal]
  )
}
