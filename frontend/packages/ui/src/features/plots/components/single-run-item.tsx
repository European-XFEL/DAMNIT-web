import { useAppSelector } from '#src/app/store/hooks'
import StatusItem from '#src/components/statuses/status-item'
import type { RunId } from '#src/data/table/table-data.types'
import { describeHiddenRuns } from '#src/features/plots/preview-plot.transforms'
import type { SingleRunKind } from '#src/features/plots/plots.types'
import { formatRun } from '#src/utils/format'

type SingleRunItemProps = {
  kind: SingleRunKind
  run: RunId
  // The other runs with data that the plot leaves out.
  hiddenCount: number
}

function SingleRunItem({ kind, run, hiddenCount }: SingleRunItemProps) {
  const proposal = useAppSelector((state) => state.metadata.proposal.value)

  return (
    <StatusItem
      label="Showing"
      value={`${formatRun(run, proposal)} only`}
      tooltip={describeHiddenRuns({ kind, hiddenCount })}
      level="warning"
    />
  )
}

export default SingleRunItem
