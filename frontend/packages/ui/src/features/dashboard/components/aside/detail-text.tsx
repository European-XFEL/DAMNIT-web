import type { ReactNode } from 'react'
import { Text, rem } from '@mantine/core'

import { mutedC } from '#src/components/headings/section-heading'
import { FONT_SIZE_DATA } from '#src/styles/fonts'

import classes from './detail-text.module.css'

// One line box for the title and either kind of value, so every row keeps the
// same rhythm whatever it holds.
const LINE_HEIGHT = rem(22)

type DataTextProps = {
  children: string
  muted?: boolean
  className?: string
}

// Italic when muted, as in the nav's placeholder: the app speaking, not the data.
export function DataText({
  children,
  muted = false,
  className,
}: DataTextProps) {
  return (
    <Text
      className={className}
      fz={FONT_SIZE_DATA}
      lh={LINE_HEIGHT}
      fs={muted ? 'italic' : undefined}
      c={muted ? mutedC : undefined}
    >
      {children}
    </Text>
  )
}

type MonoValueProps = {
  children: string
}

// A Source Code Pro glyph is a fifth wider than the sans, so mono sits one
// step under the data size, as in the grid.
export function MonoValue({ children }: MonoValueProps) {
  return (
    <Text fz="xs" lh={LINE_HEIGHT} ff="monospace">
      {children}
    </Text>
  )
}

type DetailRowProps = {
  title: string
  stacked?: boolean
  children: ReactNode
}

export function DetailRow({
  title,
  stacked = false,
  children,
}: DetailRowProps) {
  return (
    <div className={stacked ? classes.stackedRow : classes.row}>
      <Text
        component="dt"
        size="xs"
        fw={500}
        lh={LINE_HEIGHT}
        c={mutedC}
        className={classes.title}
      >
        {title}
      </Text>
      <dd className={classes.value}>{children}</dd>
    </div>
  )
}

type DetailListProps = {
  children: ReactNode
}

export function DetailList({ children }: DetailListProps) {
  return <div className={classes.list}>{children}</div>
}
