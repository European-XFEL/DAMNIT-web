import {
  Box,
  Image,
  getDefaultZIndex,
  useComputedColorScheme,
  useMantineTheme,
  rem,
  Text,
} from '@mantine/core'
import type { ComponentType } from 'react'
import {
  Arrow as LaagArrow,
  type ArrowProps,
  type LayerProps,
  type UseLayerArrowProps,
} from 'react-laag'

import CellErrorCard from '#src/components/feedback/cell-error-card'
import { SparklinePoint } from '#src/components/tooltips/sparkline-point'
import { type CellError } from '#src/utils/cell-errors'
import { assertNever } from '#src/utils/asserts'

import classes from './table-tooltip.module.css'

// react-laag's Arrow type lists two props @types/react 18.3 dropped, while its
// ArrowProps is built from the installed @types/react.
const Arrow = LaagArrow as unknown as ComponentType<ArrowProps>

export type CellTooltip =
  | { kind: 'error'; error: CellError }
  | { kind: 'image'; src: string }
  | { kind: 'sparkline'; x: number; y: number }
  | { kind: 'text'; text: string }

type TableTooltipProps = {
  target: CellTooltip
  layerProps: LayerProps
  arrowProps: UseLayerArrowProps
  arrowSize: number
  onMouseEnter: () => void
  onMouseLeave: () => void
}

const IMAGE_MAX_SIZE = 300
// The Undo notice stops at the same width and lines.
const TEXT_MAX_WIDTH = 400
const SURFACE_RADIUS = 4
const IMAGE_MARGIN = 4

function renderBody(target: CellTooltip) {
  switch (target.kind) {
    case 'error':
      return (
        <Box maw={360} px={10} py={8}>
          <CellErrorCard error={target.error} variant="tooltip" />
        </Box>
      )
    case 'image':
      return (
        <Image
          src={target.src}
          alt=""
          decoding="async"
          draggable={false}
          fit="contain"
          m={IMAGE_MARGIN}
          maw={IMAGE_MAX_SIZE}
          mah={IMAGE_MAX_SIZE}
          radius={SURFACE_RADIUS - IMAGE_MARGIN}
          style={{ pointerEvents: 'none' }}
        />
      )
    case 'text':
      return (
        <Box maw={TEXT_MAX_WIDTH} px={10} py={8}>
          <Text size="xs" c="white" lineClamp={10} className={classes.text}>
            {target.text}
          </Text>
        </Box>
      )
    case 'sparkline':
      return (
        <Box px={8} py={4} c="white">
          <SparklinePoint x={target.x} y={target.y} />
        </Box>
      )
    default:
      return assertNever(target)
  }
}

export function TableTooltip({
  target,
  layerProps,
  arrowProps,
  arrowSize,
  onMouseEnter,
  onMouseLeave,
}: TableTooltipProps) {
  const theme = useMantineTheme()
  const scheme = useComputedColorScheme('light')
  const surface =
    scheme === 'dark' ? theme.colors.dark[5] : theme.colors.gray[9]
  const { ref, style } = layerProps

  return (
    <div
      ref={ref}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      style={{
        ...style,
        background: surface,
        borderRadius: rem(SURFACE_RADIUS),
        // A tooltip inside still draws on top: at the same level, Mantine's
        // portals come later in the page than this one.
        zIndex: getDefaultZIndex('popover'),
        boxShadow:
          '0 0 0 1px var(--floating-border-color), var(--mantine-shadow-md)',
      }}
    >
      <Arrow
        {...arrowProps}
        className={classes.arrow}
        backgroundColor={surface}
        borderWidth={0}
        size={arrowSize}
      />
      {renderBody(target)}
    </div>
  )
}
