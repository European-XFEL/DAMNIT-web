import { useEffect } from 'react'
import { Stack } from '@mantine/core'
import { useCallbackRef, useDidUpdate, useFocusReturn } from '@mantine/hooks'
import { ContextMenuPortal as MantineContextMenu } from 'mantine-contextmenu'

import type { Point } from '#src/features/table/types/table.types'

import classes from './context-menu.module.css'
import ContextMenuItem, { type ContextMenuItemProps } from './context-menu-item'
import NewWindowButton from './new-window-button'

export type ContextMenuEntry = ContextMenuItemProps & {
  key: string
  windowLink?: string
}

export type ContextMenuProps = {
  position: Point
  contents: ContextMenuEntry[]
  isOpen?: boolean
  onOutsideClick?: () => void
}

function ContextMenu({
  position,
  contents,
  isOpen = false,
  onOutsideClick = () => {
    return
  },
}: ContextMenuProps) {
  const returnFocus = useFocusReturn({
    opened: isOpen,
    shouldReturnFocus: false,
  })

  // The library moves no focus, so a picked entry unmounts with focus and drops
  // it on body; hand it back to the grid, where Escape still works.
  useDidUpdate(() => {
    if (!isOpen && document.activeElement === document.body) {
      returnFocus()
    }
  }, [isOpen])

  // The parent passes a new onOutsideClick on every render, so the Escape
  // listener reads it through a ref and subscribes only as the menu opens.
  const close = useCallbackRef(onOutsideClick)

  // The grid binds Escape too, to clear the selection, and stops it there, so
  // the menu takes it first in the capture phase.
  useEffect(() => {
    if (!isOpen) {
      return
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        close()
      }
    }
    window.addEventListener('keydown', handleKeyDown, { capture: true })

    return () =>
      window.removeEventListener('keydown', handleKeyDown, { capture: true })
  }, [isOpen, close])

  return (
    isOpen && (
      <MantineContextMenu
        x={position.x}
        y={position.y}
        onHide={onOutsideClick}
        content={() => (
          <Stack gap={0}>
            {contents.map(({ key, windowLink, ...props }) =>
              windowLink === undefined ? (
                <ContextMenuItem key={key} {...props} />
              ) : (
                // Beside the item, not in it: the library draws each item as
                // a button, which cannot hold another control.
                <div key={key} className={classes.row}>
                  <ContextMenuItem {...props} />
                  <NewWindowButton
                    to={windowLink}
                    className={classes.newWindow}
                    // A click in the menu reaches the library's overlay, which
                    // cancels it, so the tab would never open.
                    onClick={(event) => {
                      event.stopPropagation()
                      onOutsideClick()
                    }}
                    // A middle-click opens the tab too, but never reaches
                    // the overlay, which closes only on a click.
                    onAuxClick={(event) => {
                      if (event.button === 1) {
                        onOutsideClick()
                      }
                    }}
                  />
                </div>
              )
            )}
          </Stack>
        )}
      />
    )
  )
}

export default ContextMenu
