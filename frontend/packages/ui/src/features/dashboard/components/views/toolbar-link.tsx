import type { MouseEventHandler, ReactNode } from 'react'
import { Link, type To } from 'react-router'
import { Button, rem } from '@mantine/core'
import type { Icon } from '@tabler/icons-react'

import themeClasses from '#src/styles/theme.module.css'

import classes from './toolbar-link.module.css'

type ToolbarLinkProps = {
  to: To
  icon: Icon
  children: ReactNode
  target?: string
  onClick?: MouseEventHandler<HTMLAnchorElement>
}

// Gray ink, as the table toolbar's buttons.
function ToolbarLink({
  to,
  icon: ButtonIcon,
  children,
  target,
  onClick,
}: ToolbarLinkProps) {
  return (
    <Button
      component={Link}
      to={to}
      target={target}
      onClick={onClick}
      variant="subtle"
      color="gray"
      c="gray.9"
      size="xs"
      fw={500}
      classNames={{ root: classes.root, section: themeClasses.leftSection }}
      leftSection={
        <ButtonIcon style={{ width: rem(14), height: rem(14) }} stroke={2} />
      }
    >
      {children}
    </Button>
  )
}

export default ToolbarLink
