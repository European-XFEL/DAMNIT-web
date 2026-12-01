import { useId } from 'react'
import { Image, ScrollArea, Skeleton, Text } from '@mantine/core'

import CellErrorCard from '#src/components/feedback/cell-error-card'
import SectionHeading from '#src/components/headings/section-heading'
import { DTYPES } from '#src/constants'
import type { RunId } from '#src/data/table/table-data.types'
import { toSparkline } from '#src/features/table/utils/cells'
import { FONT_SIZE_DATA } from '#src/styles/fonts'
import { formatDate } from '#src/utils/format'
import {
  blockKey,
  type VariableBlock,
  type VariableGroupBlock,
} from '#src/utils/variable-blocks'

import { DataText, DetailList, DetailRow, MonoValue } from './detail-text'
import classes from './run-details.module.css'
import type { RunEntry } from './run-entries'
import Sparkline from './sparkline'
import { useRunEntries } from './use-run-entries'

type EntryValueProps = {
  entry: RunEntry
}

function EntryValue({ entry }: EntryValueProps) {
  if (entry.state === 'error') {
    return <CellErrorCard error={entry.error} variant="panel" />
  }
  if (entry.state === 'blank') {
    return <DataText muted>No value</DataText>
  }
  // A sparkline's height is known before it loads, so its skeleton keeps the
  // rows below from moving when it arrives.
  if (entry.state === 'loading') {
    return entry.dtype === DTYPES.array1d ? (
      <Skeleton className={classes.sparkline} radius="sm" />
    ) : (
      <Skeleton mt={4} h={12} w={120} radius="sm" />
    )
  }

  const { value, dtype } = entry
  switch (dtype) {
    case DTYPES.image:
      return (
        <Image
          className={classes.image}
          src={String(value)}
          alt={entry.title}
        />
      )
    case DTYPES.array1d: {
      const sparkline = toSparkline(value)
      return sparkline ? (
        <Sparkline
          {...sparkline}
          label={entry.title}
          className={classes.sparkline}
        />
      ) : (
        <DataText>{String(value)}</DataText>
      )
    }
    case DTYPES.number:
      return <MonoValue>{String(value)}</MonoValue>
    case DTYPES.timestamp:
      return <MonoValue>{formatDate(Number(value))}</MonoValue>
    // Any other dtype prints the way the grid's text fallback prints it.
    default:
      return <DataText>{String(value)}</DataText>
  }
}

// An image or a sparkline, or the skeleton standing in for one, needs the
// panel's width, and sits under its title as it does with its variable open.
function isStacked(entry: RunEntry) {
  if (entry.state === 'loading') {
    return entry.dtype === DTYPES.image || entry.dtype === DTYPES.array1d
  }
  if (entry.state !== 'value') {
    return false
  }

  return (
    entry.dtype === DTYPES.image ||
    (entry.dtype === DTYPES.array1d && toSparkline(entry.value) != null)
  )
}

type EntryRowProps = {
  entry: RunEntry
}

function EntryRow({ entry }: EntryRowProps) {
  return (
    <DetailRow title={entry.columnTitle} stacked={isStacked(entry)}>
      <EntryValue entry={entry} />
    </DetailRow>
  )
}

type GroupBlockProps = {
  block: VariableGroupBlock<RunEntry>
}

// Members go by their short title, since the heading above says the rest.
function GroupBlock({ block }: GroupBlockProps) {
  const headingId = useId()

  return (
    <div role="group" aria-labelledby={headingId} className={classes.group}>
      <SectionHeading id={headingId}>{block.title}</SectionHeading>
      <dl className={classes.members}>
        {block.members.map((entry) => (
          <EntryRow key={entry.name} entry={entry} />
        ))}
      </dl>
    </div>
  )
}

type ActiveVariableViewProps = {
  block: VariableBlock<RunEntry>
}

function ActiveVariableView({ block }: ActiveVariableViewProps) {
  const entry = block.kind === 'group' ? block.members[0] : block

  return (
    <div className={classes.view}>
      {block.kind === 'group' && <SectionHeading>{block.title}</SectionHeading>}
      <dl>
        <Text component="dt" fz={FONT_SIZE_DATA} fw={500}>
          {entry.columnTitle}
        </Text>
        <dd>
          <EntryValue entry={entry} />
        </dd>
      </dl>
    </div>
  )
}

type Section =
  | { kind: 'group'; block: VariableGroupBlock<RunEntry> }
  | { kind: 'entries'; key: string; entries: RunEntry[] }

// A heading may not sit inside a <dl>, so ungrouped entries between groups
// share a list, keyed by the group above to stay mounted as its rows change.
function toSections(blocks: VariableBlock<RunEntry>[]): Section[] {
  const sections: Section[] = []
  for (const block of blocks) {
    if (block.kind === 'group') {
      sections.push({ kind: 'group', block })
      continue
    }

    const last = sections.at(-1)
    if (last?.kind === 'entries') {
      last.entries.push(block)
    } else {
      const key = last ? `entries:after:${blockKey(last.block)}` : 'entries'
      sections.push({ kind: 'entries', key, entries: [block] })
    }
  }
  return sections
}

type EntryListProps = {
  blocks: VariableBlock<RunEntry>[]
}

function EntryList({ blocks }: EntryListProps) {
  return (
    <DetailList>
      {toSections(blocks).map((section) =>
        section.kind === 'group' ? (
          <GroupBlock key={blockKey(section.block)} block={section.block} />
        ) : (
          <dl key={section.key}>
            {section.entries.map((entry) => (
              <EntryRow key={entry.name} entry={entry} />
            ))}
          </dl>
        )
      )}
    </DetailList>
  )
}

type RunDetailsProps = {
  run: RunId
  variable: string | null
}

function RunDetails({ run, variable }: RunDetailsProps) {
  const blocks = useRunEntries(run, variable)
  if (blocks == null) {
    return null
  }

  if (blocks.length === 0) {
    return <DataText muted>No values to show</DataText>
  }

  return (
    <ScrollArea h="100%" offsetScrollbars>
      {variable != null ? (
        <ActiveVariableView block={blocks[0]} />
      ) : (
        <EntryList blocks={blocks} />
      )}
    </ScrollArea>
  )
}

export default RunDetails
