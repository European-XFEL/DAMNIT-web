import type { ReactNode } from 'react'
import { Group, Stack, Text } from '@mantine/core'
import { ContextMenuItem as MantineContextMenuItem } from 'mantine-contextmenu'

import classes from './context-menu-item.module.css'

export type ContextMenuItemOptions = {
  key: string
  icon: ReactNode
  title: string
  subtitle: string
  onClick: () => void
}

type ContextMenuItemProps = Omit<ContextMenuItemOptions, 'key'>

// The icon sits in the title rather than the library's icon slot, which nudges
// it 2 px up to centre on a single line.
function ContextMenuItem({
  icon,
  title,
  subtitle,
  onClick,
}: ContextMenuItemProps) {
  return (
    <MantineContextMenuItem
      className={classes.item}
      title={
        <Group gap="var(--icon-gap-xs)" wrap="nowrap" align="flex-start">
          <span className={classes.icon}>{icon}</span>
          <Stack gap={0}>
            <Text size="xs">{title}</Text>
            {subtitle && (
              <Text size="xxs" c="gray.7">
                {subtitle}
              </Text>
            )}
          </Stack>
        </Group>
      }
      onClick={onClick}
      // The click goes on to the library's overlay, which closes the menu.
      onHide={() => {}}
    />
  )
}

export default ContextMenuItem
