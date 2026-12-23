import type { ApolloClient } from '@apollo/client'

import { parseRunKey } from '#src/data/table/table-data.transforms'
import {
  PREVIEW_DATA,
  PREVIEW_META,
  writePreviewCells,
  type PreviewRunsResult,
  type PreviewRunsVariables,
} from '#src/features/plots/preview-plot.graphql'
import {
  settledRuns,
  type PreviewFields,
  type Settled,
} from '#src/features/plots/utils/preview-runs'

const DOCUMENTS = { meta: PREVIEW_META, data: PREVIEW_DATA }

type ReadPreviewsOptions = {
  proposal: string
  fields: PreviewFields
  // Run keys, each of its own proposal
  runs: string[]
  variable: string
  // Aborting it drops the request from the priority link's queue, so a closed
  // plot stops holding up the table.
  signal: AbortSignal
}

// Null once the signal aborts, so a closed plot settles nothing. It writes the
// response by hand: Apollo's own write keeps a removed cell in the run's cells.
export async function readPreviews(
  client: ApolloClient<object>,
  { proposal, fields, runs, variable, signal }: ReadPreviewsOptions
): Promise<Settled | null> {
  const { query, fragment } = DOCUMENTS[fields]
  const data = await client
    .query<PreviewRunsResult, PreviewRunsVariables>({
      query,
      variables: {
        proposal,
        ids: runs.map(parseRunKey),
        per_page: runs.length,
        variable,
      },
      fetchPolicy: 'no-cache',
      errorPolicy: 'all',
      // A shared fetch would carry only the first caller's signal
      context: { queryDeduplication: false, fetchOptions: { signal } },
    })
    .then(
      (result) => result.data,
      () => null
    )

  if (signal.aborted) {
    return null
  }

  if (data) {
    writePreviewCells(client.cache, { fragment, data })
  }

  return settledRuns(runs, data)
}
