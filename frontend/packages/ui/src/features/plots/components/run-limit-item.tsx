import StatusItem from '#src/components/statuses/status-item'
import { PREVIEW_RUN_LIMIT } from '#src/features/plots/plots.constants'
import { describeLeftOutRuns } from '#src/features/plots/preview-plot.transforms'

type RunLimitItemProps = {
  total: number
}

function RunLimitItem({ total }: RunLimitItemProps) {
  return (
    <StatusItem
      label="Showing"
      value={`First ${PREVIEW_RUN_LIMIT} of ${total} runs`}
      tooltip={describeLeftOutRuns(total - PREVIEW_RUN_LIMIT)}
      level="warning"
    />
  )
}

export default RunLimitItem
