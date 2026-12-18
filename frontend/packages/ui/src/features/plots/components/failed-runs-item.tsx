import RetryIcon from '#src/components/icons/retry-icon'
import StatusItem from '#src/components/statuses/status-item'
import { describeFailedRuns } from '#src/features/plots/preview-plot.transforms'
import type { RunId } from '#src/data/table/table-data.types'
import { formatRunCount } from '#src/utils/format'

type FailedRunsItemProps = {
  // The runs out of tries for their data, while the others are displayed.
  runs: RunId[]
  onRetry: () => void
  retrying: boolean
}

function FailedRunsItem({ runs, onRetry, retrying }: FailedRunsItemProps) {
  return (
    <StatusItem
      label="Not loaded"
      value={formatRunCount(runs.length)}
      tooltip={describeFailedRuns(runs)}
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
