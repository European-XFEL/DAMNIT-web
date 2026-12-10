import type { ReactNode } from 'react'
import { Group } from '@mantine/core'

import {
  VIEW_TOOLBAR_HEIGHT,
  VIEW_TOOLBAR_RULE_WIDTH,
} from './view-toolbar.constants'

type ViewToolbarProps = {
  children?: ReactNode
}

function ViewToolbar({ children }: ViewToolbarProps) {
  return (
    <Group
      h={VIEW_TOOLBAR_HEIGHT}
      px={6}
      gap={4}
      style={{
        flex: 'none',
        // The rule sits under the row rather than inside it, so the buttons
        // center on a whole pixel.
        boxSizing: 'content-box',
        borderBottom: `${VIEW_TOOLBAR_RULE_WIDTH}px solid var(--app-shell-border-color)`,
      }}
    >
      {children}
    </Group>
  )
}

export default ViewToolbar
