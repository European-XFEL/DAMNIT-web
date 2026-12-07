// The dtypes the server's @lightweight directive holds back on the table's
// first pass (mirrors the API's HEAVY_DATA). A null value with one of these is
// a blank still being fetched; a null with any other dtype is a genuinely empty
// cell. Shared so the client and the mock server track the API in lockstep.
export const HEAVY_DTYPES = new Set<string>(['image', 'array1d'])

// The preview dtypes the plots feature can render; only an array carries dims
// and coords. Named like the summary dtypes above but a different payload.
export const PREVIEW_ARRAY_DTYPES = ['array1d', 'array2d'] as const
export const PREVIEW_SCALAR_DTYPES = [
  'image',
  'number',
  'string',
  'boolean',
  'timestamp',
  'none',
] as const

export const PREVIEW_DTYPES = new Set<string>([
  ...PREVIEW_ARRAY_DTYPES,
  ...PREVIEW_SCALAR_DTYPES,
])

type CellIdParts = {
  database: string
  proposal: string
  run: number
  name: string
}

// The server's cell id, built the same way `DamnitRun._iter_cells` builds it.
// Apollo keys `Cell` on it, so anything that spells it differently mints a
// second entity for the same cell. `database` leads and is not the proposal: a
// guest run is served through one database and reports another proposal.
export function cellId({ database, proposal, run, name }: CellIdParts): string {
  return `${database}:${proposal}:${run}:${name}`
}
