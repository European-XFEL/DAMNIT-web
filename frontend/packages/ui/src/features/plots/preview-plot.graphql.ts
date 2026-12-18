import {
  gql,
  type ApolloCache,
  type DocumentNode,
  type InMemoryCache,
} from '@apollo/client'

import type { RunId } from '#src/data/table/table-data.types'
import {
  PREVIEW_DATA_QUERY_NAME,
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

type BuildPreviewDocumentsOptions = { name: string; cellFields: string }

// The priority link queues each query by its name, and the mock server resolves
// by it, so the two cannot share one.
const buildPreviewDocuments = ({
  name,
  cellFields,
}: BuildPreviewDocumentsOptions) => ({
  query: gql`
    query ${name}(
      $proposal: String
      $ids: [RunIdInput!]
      $per_page: Int
      $variable: String!
    ) {
      runs(database: { proposal: $proposal }, ids: $ids, per_page: $per_page) {
        proposal
        run
        cells(names: [$variable]) {
          id
          name
          ${cellFields}
        }
      }
    }
  `,
  fragment: gql`
    fragment ${name}Cell on Cell {
      id
      name
      ${cellFields}
    }
  `,
})

// Reads only the run files' headers, so a plot learns what each run holds
// before it fetches any data.
export const PREVIEW_META = buildPreviewDocuments({
  name: PREVIEW_META_QUERY_NAME,
  cellFields: `preview { ${PREVIEW_META_FIELDS} }`,
})

// The priority link queues this by name, ahead of the table's deferred pass.
export const PREVIEW_DATA = buildPreviewDocuments({
  name: PREVIEW_DATA_QUERY_NAME,
  cellFields: `preview { ${PREVIEW_DATA_FIELDS} }`,
})

// A cell's times alone, read or written without touching its preview.
export const PREVIEW_CELL_TIMES = gql`
  fragment PreviewCellTimes on Cell {
    id
    name
    computed_at
    newest_computed_at @client
  }
`

type WritePreviewCellsOptions = {
  fragment: DocumentNode
  data: PreviewRunsResult
}

// Each answered cell alone, never through `runs`: that field is the table's
// run list, which would gain the plot's runs with cells it cannot draw.
export function writePreviewCells(
  cache: ApolloCache<unknown>,
  { fragment, data }: WritePreviewCellsOptions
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
      newest_computed_at
      preview {
        ${PREVIEW_DATA_FIELDS}
      }
    }
  }
`

// Kept on the cell, so a plot opened again still knows a push that a late
// table page rolled back.
const NEWEST_CELL_TIME = gql`
  fragment NewestCellTime on Cell {
    newest_computed_at @client
  }
`

const CELL_ID = gql`
  fragment CellId on Cell {
    id
  }
`

// `times` maps a cell id to the newest `computed_at` seen for it
export function writeNewestCellTimes(
  cache: ApolloCache<unknown>,
  times: ReadonlyMap<string, number>
) {
  cache.batch({
    update: (cache) => {
      for (const [id, time] of times) {
        const cacheId = cache.identify({ __typename: 'Cell', id })
        // A request can evict the cell after the render that saw it, and a
        // write by id would bring it back with this time alone
        if (!cache.readFragment({ id: cacheId, fragment: CELL_ID })) {
          continue
        }

        const ref = cache.writeFragment({
          id: cacheId,
          fragment: NEWEST_CELL_TIME,
          data: { __typename: 'Cell', newest_computed_at: time },
        })
        // As in `writePreviewCells`, a write by id would keep the cell
        if (ref) {
          ;(cache as InMemoryCache).release(ref.__ref)
        }
      }
    },
  })
}

export type PreviewCell = {
  id: string
  name: string
  computed_at?: number | null
  newest_computed_at?: number | null
  // Null where the read failed, which another request may fix.
  preview?: CellPreview | null
}

export type PreviewRunsResult = {
  runs: (RunId & { cells: PreviewCell[] })[]
}

export type PreviewRunsVariables = {
  proposal: string
  ids: RunId[]
  per_page: number
  variable: string
}
