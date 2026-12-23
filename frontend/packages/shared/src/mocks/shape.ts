import { HEAVY_DTYPES, cellId } from '../constants'

import type { Meta, RunData, RunId } from './types'

// The app's REST surfaces (auth and context file), as BASE_URL-relative path
// prefixes. Both mock guards fail loudly on any of these they don't cover, so
// mock drift surfaces immediately instead of as a silently broken page.
export const REST_API_PREFIXES = ['oauth/', 'contextfile/']

// The time the seeded examples were computed at. Live pushes are stamped after
// it, as the server stamps each push later than the data before it.
export const SEED_TIMESTAMP_MS = 1_700_000_000_000

// The metadata snapshot for one proposal. `runs` is a list of (proposal, run)
// pairs, server-ordered: the queried proposal's own runs, then any guest's.
// `__typename` rides on every object so Apollo can normalize the runs the same
// way the real server lets it.
export function shapeMetadata(
  meta: Pick<Meta, 'variables' | 'runs' | 'guestRuns' | 'tags' | 'groups'>,
  proposal: string
) {
  return {
    __typename: 'TableMeta',
    variables: meta.variables,
    runs: [
      ...meta.runs.map((run) => ({ proposal, run })),
      ...(meta.guestRuns ?? []),
    ].map((run) => ({ __typename: 'RunId', ...run })),
    tags: meta.tags,
    groups: meta.groups ?? {},
  }
}

// One cell's wire object, shared by the query and subscription mocks so the
// composite `Cell` shape stays identical on both paths.
function shapeCell(
  name: string,
  cell: RunData['variables'][string],
  { database, proposal, run, lightweight = false }: ShapeCellOptions
) {
  return {
    __typename: 'Cell',
    id: cellId({ database, proposal, run, name }),
    name,
    // Sent even when the example has none: the query selects both, so a cell
    // missing one leaves the cache read incomplete and every replay refetches.
    error: 'error' in cell ? { __typename: 'CellError', ...cell.error } : null,
    computed_at: cell.computed_at ?? null,
    summary: {
      __typename: 'CellSummary',
      // Mirrors the real @lightweight pass.
      value: lightweight && HEAVY_DTYPES.has(cell.dtype) ? null : cell.value,
      dtype: cell.dtype,
    },
  }
}

// One run's wire object: the identity trio Apollo keys the run by, plus cells
// whose ids are built from that same trio. Shared by the query mock and the
// subscription mock, so the two cannot disagree on how a run and its cells are
// keyed, and a live push lands on the run the table already holds.
export function shapeRun(
  variables: RunData['variables'],
  options: ShapeRunOptions
) {
  const { database, proposal, run, names } = options
  return {
    __typename: 'DamnitRun',
    database,
    proposal,
    run,
    cells: Object.entries(variables)
      .filter(([name]) => names == null || names.includes(name))
      .map(([name, cell]) => shapeCell(name, cell, options)),
  }
}

// The logical run number the grid rows use, not the source run number: in the
// xpcs example, run 1 comes from source run 6, so a mix-up keys to no row.
export function runNumber(run: RunData) {
  return Number(run.variables.run?.value ?? run.source.run_number)
}

// The open proposal's runs name no proposal, so they take the database's
export function runIdOf(run: RunData, database: string): RunId {
  return { proposal: run.proposal ?? database, run: runNumber(run) }
}

export function shapeTableData(
  data: RunData[],
  { proposal, names, lightweight = false }: ShapeTableDataOptions
) {
  return {
    runs: data.map((run) =>
      shapeRun(run.variables, {
        // `database` is the addressing handle the client sent, and a guest
        // proposal's run sits in that database too.
        database: proposal,
        ...runIdOf(run, proposal),
        names,
        lightweight,
      })
    ),
  }
}

function toBase64(bytes: ArrayBuffer) {
  let text = ''
  for (const byte of new Uint8Array(bytes)) {
    text += String.fromCharCode(byte)
  }

  return btoa(text)
}

// The examples save a NaN as null, as the old JSON answer did
export function encodeFloat32(values: (number | null)[]) {
  return toBase64(Float32Array.from(values, (value) => value ?? NaN).buffer)
}

export function encodeFloat64(values: (number | null)[]) {
  return toBase64(Float64Array.from(values, (value) => value ?? NaN).buffer)
}

type ShapePreviewOptions = {
  full: boolean
  computedAt?: number | null
}

// An example stores its preview in the old `extracted_data` format. This
// converts it to `Cell.preview`, the meta request's fields alone unless `full`.
export function shapePreview(
  preview: ExamplePreview,
  { full, computedAt = null }: ShapePreviewOptions
) {
  if (preview.dtype === 'none') {
    return {
      __typename: 'PreviewUnavailable',
      reason: 'unsupported',
      detail: null,
    }
  }

  const rows = Array.isArray(preview.data) ? (preview.data as unknown[]) : null
  const isArray = preview.dtype === 'array1d' || preview.dtype === 'array2d'
  const type = {
    __typename: 'PreviewData',
    dtype: preview.dtype,
    name: preview.name,
    dims: preview.dtype === 'image' ? ['y', 'x'] : (preview.dims ?? []),
    shape: arrayShape(preview, rows),
  }
  if (!full) {
    return type
  }

  const coords = Object.fromEntries(
    Object.entries(preview.coords ?? {}).map(([dim, values]) => [
      dim,
      values.every((value) => typeof value === 'number')
        ? encodeFloat64(values as number[])
        : values,
    ])
  )

  const encode = preview.dtype === 'array1d' ? encodeFloat64 : encodeFloat32

  return {
    ...type,
    coords: isArray ? coords : null,
    attrs: preview.attrs ?? {},
    data: isArray
      ? encode((rows ?? []).flat() as (number | null)[])
      : preview.data,
    computed_at: computedAt,
  }
}

function arrayShape(preview: ExamplePreview, rows: unknown[] | null): number[] {
  switch (preview.dtype) {
    case 'image':
      return preview.attrs?.shape ?? []
    case 'array2d':
      return rows ? [rows.length, (rows[0] as unknown[]).length] : []
    case 'array1d':
      return rows ? [rows.length] : []
    default:
      return []
  }
}

export type ExamplePreview = {
  dtype: string
  name: string
  data: unknown
  dims?: string[]
  coords?: Record<string, (number | string)[]>
  attrs?: { shape?: number[]; [attr: string]: unknown }
}

type ShapePreviewRunOptions = {
  database: string
  proposal: string
  run: number
  variable: string
  // The fields the request selects past the cell's id and name
  cell: Record<string, unknown>
}

export function shapePreviewRun({
  database,
  proposal,
  run,
  variable,
  cell,
}: ShapePreviewRunOptions) {
  return {
    __typename: 'DamnitRun',
    database,
    proposal,
    run,
    cells: [
      {
        __typename: 'Cell',
        id: cellId({ database, proposal, run, name: variable }),
        name: variable,
        ...cell,
      },
    ],
  }
}

type ShapeCellOptions = {
  database: string
  proposal: string
  run: number
  lightweight?: boolean
}

// A run takes everything a cell takes, because it forwards the bag straight
// through, plus the name filter that only makes sense over a whole run.
type ShapeRunOptions = ShapeCellOptions & {
  names?: string[] | null
}

type ShapeTableDataOptions = {
  proposal: string
  names?: string[] | null
  lightweight?: boolean
}

// A GraphQL error response (not a network error) surfaces mock drift
// immediately without tripping Apollo's RetryLink into an endless retry.
export function unmockedOperationError(operationName: string) {
  return { errors: [{ message: `Unmocked operation: ${operationName}` }] }
}
