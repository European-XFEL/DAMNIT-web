import type { ReactNode } from 'react'
import { Group } from '@mantine/core'

type ViewToolbarProps = {
  children?: ReactNode
}

function ViewToolbar({ children }: ViewToolbarProps) {
  return (
    <Group
      h={40}
      px={6}
      gap={4}
      style={{
        flex: 'none',
        // The rule sits under the 40 px row rather than inside it, so the
        // buttons center on a whole pixel.
        boxSizing: 'content-box',
        borderBottom: '1px solid var(--app-shell-border-color)',
      }}
    >
      {children}
    </Group>
  )
}

export default ViewToolbar
