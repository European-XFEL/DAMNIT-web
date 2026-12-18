import { rem, Text } from '@mantine/core'
import { IconLock } from '@tabler/icons-react'

import { useAppSelector } from '#src/app/store/hooks'
import StatusItem from '#src/components/statuses/status-item'
import { useEditable } from '#src/data/table/use-editable'

// Its advice to edit comments in the GUI holds only where the web cannot. A
// disabled control says why itself, so the lock stays off then.
function ReadOnlyItem() {
  const proposal = useAppSelector((state) => state.metadata.proposal.value)
  const edit = useEditable(proposal)
  if (edit.status !== 'hidden') {
    return null
  }

  return (
    <StatusItem
      aria-label="Read-only"
      tooltip={
        <>
          <Text span inherit fw={600} display="block">
            Read-only.
          </Text>{' '}
          To edit comments or the context file, or to reprocess runs, use the
          DAMNIT GUI.
        </>
      }
      icon={
        <IconLock
          style={{ width: rem(16), height: rem(16) }}
          stroke={1.5}
          aria-hidden
        />
      }
    />
  )
}

export default ReadOnlyItem
