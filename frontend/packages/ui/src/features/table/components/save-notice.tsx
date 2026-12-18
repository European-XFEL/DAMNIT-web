import { Button, Group, Stack, Text } from '@mantine/core'
import { useClipboard } from '@mantine/hooks'

import classes from './save-notice.module.css'

const COPIED_RESET_MS = 1500

type SaveNoticeProps = {
  label?: string
  text?: string
  actions?: { label: string; onClick: () => void }[]
  // Copy puts this on the clipboard, even where the notice shows no text, as
  // for a batch of different texts.
  copyText?: string
}

function copyLabelOf(clipboard: ReturnType<typeof useClipboard>) {
  if (clipboard.error) {
    return 'Copy failed'
  }

  return clipboard.copied ? 'Copied' : 'Copy'
}

function SaveNotice({ label, text, actions = [], copyText }: SaveNoticeProps) {
  const clipboard = useClipboard({ timeout: COPIED_RESET_MS })
  const copyLabel = copyLabelOf(clipboard)

  const buttons = [
    ...actions,
    copyText === undefined
      ? undefined
      : {
          label: copyLabel,
          onClick: () => {
            // Mantine 7 keeps a failed copy's error through a later success.
            if (clipboard.error) {
              clipboard.reset()
            }
            clipboard.copy(copyText)
          },
        },
  ].filter((button) => button !== undefined)

  return (
    <Stack gap={6}>
      {text === undefined ? null : (
        <Text size="xs" lineClamp={10} className={classes.text}>
          {label === undefined ? null : (
            <Text span inherit c="gray.7">
              {label}{' '}
            </Text>
          )}
          {text}
        </Text>
      )}
      <Group gap={6}>
        {buttons.map(({ label: buttonLabel, onClick }, index) => (
          // Keyed by place, as Copy's label changes once it copies.
          <Button
            key={index}
            size="compact-xs"
            variant="light"
            c="indigo.8"
            onClick={onClick}
          >
            {buttonLabel}
          </Button>
        ))}
      </Group>
    </Stack>
  )
}

export default SaveNotice
