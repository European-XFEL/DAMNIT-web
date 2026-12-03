import {
  gql,
  type ApolloCache,
  type DocumentNode,
  type InMemoryCache,
} from '@apollo/client'

import type { RunId } from '#src/data/table/table-data.types'
import {
  PREVIEW_DATA_QUERY_NAME,
  PREVIEW_TIMES_QUERY_NAME,
  PREVIEW_META_QUERY_NAME,
} from '#src/graphql/operation-names'

import type { CellPreview } from './preview-plot.types'

const PREVIEW_META_FIELDS = `
  __typename
  ... on PreviewData {
    dtype
    name
    dims
    shape
  }
  ... on PreviewUnavailable {
    reason
    detail
  }
`

const PREVIEW_DATA_FIELDS = `
  ${PREVIEW_META_FIELDS}
  ... on PreviewData {
    coords
    attrs
    data
    computed_at
  }
`

// The priority link queues each query by its name, and the mock server resolves
// by it, so the three cannot share one.
const buildPreviewRunsQuery = ({
  name,
  cellFields,
}: {
  name: string
  cellFields: string
}) => gql`
  query ${name}(
    $proposal: String
    $ids: [RunIdInput!]
    $per_page: Int
    $variable: String!
  ) {
    runs(database: { proposal: $proposal }, ids: $ids, per_page: $per_page) {
      run
      cells(names: [$variable]) {
        id
        name
        ${cellFields}
      }
    }
  }
`

const buildCellFragment = ({
  name,
  cellFields,
}: {
  name: string
  cellFields: string
}) => gql`
  fragment ${name} on Cell {
    id
    name
    ${cellFields}
  }
`

const META_CELL_FIELDS = `preview { ${PREVIEW_META_FIELDS} }`
const DATA_CELL_FIELDS = `preview { ${PREVIEW_DATA_FIELDS} }`
const TIMES_CELL_FIELDS = 'computed_at'

// Reads only the run files' headers, so a plot learns what each run holds
// before it fetches any data.
export const PREVIEW_META_QUERY = buildPreviewRunsQuery({
  name: PREVIEW_META_QUERY_NAME,
  cellFields: META_CELL_FIELDS,
})
export const PREVIEW_META_CELL = buildCellFragment({
  name: 'PreviewMetaCell',
  cellFields: META_CELL_FIELDS,
})

// The priority link queues this by name, ahead of the table's deferred pass.
export const PREVIEW_DATA_QUERY = buildPreviewRunsQuery({
  name: PREVIEW_DATA_QUERY_NAME,
  cellFields: DATA_CELL_FIELDS,
})
export const PREVIEW_DATA_CELL = buildCellFragment({
  name: 'PreviewDataCell',
  cellFields: DATA_CELL_FIELDS,
})

// The drawn runs' cell times, asked after a reconnect. It reads only the
// database.
export const PREVIEW_TIMES_QUERY = buildPreviewRunsQuery({
  name: PREVIEW_TIMES_QUERY_NAME,
  cellFields: TIMES_CELL_FIELDS,
})
export const PREVIEW_TIMES_CELL = buildCellFragment({
  name: 'PreviewTimesCell',
  cellFields: TIMES_CELL_FIELDS,
})

// Each answered cell alone, never through `runs`: that field is the table's
// run list, which would gain the plot's runs with cells it cannot draw.
export function writePreviewCells(
  cache: ApolloCache<unknown>,
  { fragment, data }: { fragment: DocumentNode; data: PreviewRunsResult }
) {
  // One broadcast for all of them: each write on its own re-reads every cell
  // the plot watches, 6.6 s in all for 1000 runs.
  cache.batch({
    update: (cache) => {
      for (const cell of data.runs.flatMap((run) => run.cells)) {
        // A failed read's null would replace the data the plot still draws
        if (cell.preview === null) {
          continue
        }

        const ref = cache.writeFragment({
          id: cache.identify({ __typename: 'Cell', id: cell.id }),
          fragment,
          // Without its typename the write stores an empty entity
          data: { __typename: 'Cell', ...cell },
        })
        // A write by id keeps its cell through the collection that runs as a
        // proposal is left, so let go of it at once.
        if (ref) {
          ;(cache as InMemoryCache).release(ref.__ref)
        }
      }
    },
  })
}

// Read from the cache, never sent: the plot's cells by id, through the
// `cachedCells` type policy.
export const CACHED_PREVIEWS_QUERY = gql`
  query CachedPreviewsQuery($ids: [String!]!) {
    cachedCells(ids: $ids) @client {
      id
      name
      computed_at
      preview {
        ${PREVIEW_DATA_FIELDS}
      }
    }
  }
`

export type PreviewCell = {
  id: string
  name: string
  computed_at?: number | null
  // Null where the read failed, which another request may fix.
  preview?: CellPreview | null
}

export type PreviewRunsResult = {
  runs: { run: number; cells: PreviewCell[] }[]
}

export type PreviewRunsVariables = {
  proposal: string
  ids: RunId[]
  per_page: number
  variable: string
}
