import { useAppSelector } from '#src/app/store/hooks'
import RetryIcon from '#src/components/icons/retry-icon'
import StatusItem from '#src/components/statuses/status-item'
import type { RunId } from '#src/data/table/table-data.types'
import { describeFailedRuns } from '#src/features/plots/preview-plot.transforms'
import { formatRunCount } from '#src/utils/format'

type FailedRunsItemProps = {
  // The runs out of tries for their data, while the others are displayed.
  runs: RunId[]
  onRetry: () => void
  retrying: boolean
}

function FailedRunsItem({ runs, onRetry, retrying }: FailedRunsItemProps) {
  const proposal = useAppSelector((state) => state.metadata.proposal.value)

  return (
    <StatusItem
      label="Not loaded"
      value={formatRunCount(runs.length)}
      tooltip={describeFailedRuns(runs, proposal)}
      // A tap says which runs before it asks for them again.
      action={{
        label: 'Try again',
        icon: <RetryIcon />,
        onClick: onRetry,
        busy: retrying,
        bubbleOnly: true,
      }}
      level="warning"
    />
  )
}

export default FailedRunsItem
