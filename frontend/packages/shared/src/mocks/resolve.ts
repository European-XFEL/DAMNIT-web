import { isMatch, sortBy } from 'lodash-es'

import {
  runIdOf,
  runNumber,
  shapeMetadata,
  shapePreview,
  shapePreviewRun,
  shapeTableData,
  unmockedOperationError,
  type ExamplePreview,
} from './shape'
import type { TableViews } from './table-views'
import type { RunData, RunId, Runs } from './types'

// Thrown by a data source when the requested example data does not exist, so
// the resolver reports the operation as unmocked drift instead of a hard error.
export class MockDataNotFound extends Error {}

// How resolveOperation reads example data. Each transport implements it its own
// way: the demo fetches over HTTP, the e2e suite reads the filesystem. A source
// throws MockDataNotFound when the requested data is absent.
export type MockDataSource = {
  runs(proposal: string): Promise<Runs>
  extractedData(options: {
    proposal: string
    run: number
    variable: string
  }): Promise<unknown>
  proposalMetadata(options: { proposalNumbers?: number[] }): Promise<unknown>
  tableViews: TableViews
}

export type Resolution = {
  resolved: boolean
  body: Record<string, unknown>
}

type ResolveOperationOptions = {
  variables: Record<string, unknown>
  source: MockDataSource
}

export async function resolveOperation(
  operationName: string,
  { variables, source }: ResolveOperationOptions
): Promise<Resolution> {
  const proposal = variables.proposal as string

  try {
    switch (operationName) {
      case 'TableMetaQuery': {
        const { meta } = await source.runs(proposal)
        return resolved({ metadata: shapeMetadata(meta, proposal) })
      }
      case 'TableDataQuery':
      case 'LightweightTableDataQuery':
      case 'DeferredTableDataQuery':
      case 'SelectedRunQuery': {
        const { data } = await source.runs(proposal)
        const names = variables.names as string[] | null | undefined
        const ids = variables.ids as RunId[] | null | undefined
        const runs = ids
          ? data.filter((run) =>
              ids.some((id) => isMatch(id, runIdOf(run, proposal)))
            )
          : data

        // The API's defaults, so a query that sends no `per_page`, such as
        // SelectedRunQuery, gets the same 10 runs it would from the server.
        const page = (variables.page as number | null | undefined) ?? 1
        const perPage = (variables.per_page as number | null | undefined) ?? 10

        // Pages in the API's order, whatever order an example lists them in: the
        // open proposal's runs, which name no proposal, then guests' by proposal.
        const pageRuns = sortBy(runs, [
          (run) => run.proposal ?? '',
          runNumber,
        ]).slice((page - 1) * perPage, page * perPage)

        return resolved(
          shapeTableData(pageRuns, {
            proposal,
            names,
            lightweight: operationName === 'LightweightTableDataQuery',
          })
        )
      }
      case 'PreviewMetaQuery':
      case 'PreviewDataQuery': {
        const ids = variables.ids as RunId[] | undefined
        // Every caller skips an empty run set, so a preview asking for no runs
        // means the query drifted rather than the plot being empty.
        if (!ids?.length) {
          return unresolved(operationName)
        }

        const variable = variables.variable as string
        const full = operationName === 'PreviewDataQuery'
        // A run with no example data throws MockDataNotFound, failing the
        // request as drift: answered as missing, the drift would go unseen.
        const [saved, { data }] = await Promise.all([
          Promise.all(
            ids.map((id) => source.extractedData({ ...id, variable }))
          ),
          // Only the data request's preview carries computed_at.
          full ? source.runs(proposal) : { data: [] },
        ])

        return resolved({
          runs: ids.map((id, index) =>
            shapePreviewRun({
              database: proposal,
              ...id,
              variable,
              cell: {
                preview: shapePreview(saved[index] as ExamplePreview, {
                  full,
                  computedAt: computedAtOf(data, {
                    id,
                    database: proposal,
                    variable,
                  }),
                }),
              },
            })
          ),
        })
      }
      case 'TableViewQuery':
        return resolved({
          default_view: {
            __typename: 'View',
            ...source.tableViews.read(proposal),
          },
        })
      case 'ChangeTableViewMutation':
        return resolved({
          change_default_view: {
            __typename: 'View',
            last_change_id: source.tableViews.change(
              proposal,
              variables.patch as Parameters<TableViews['change']>[1]
            ),
          },
        })
      case 'ProposalMetadata': {
        const metadata = await source.proposalMetadata({
          proposalNumbers: variables.proposalNumbers as number[] | undefined,
        })
        return resolved({ proposal_metadata: metadata })
      }
    }
  } catch (error) {
    if (error instanceof MockDataNotFound) {
      return unresolved(operationName)
    }
    throw error
  }

  return unresolved(operationName)
}

function resolved(data: unknown): Resolution {
  return { resolved: true, body: { data } }
}

function unresolved(operationName: string): Resolution {
  return { resolved: false, body: unmockedOperationError(operationName) }
}

type ComputedAtOfOptions = {
  id: RunId
  database: string
  variable: string
}

function computedAtOf(
  data: RunData[],
  { id, database, variable }: ComputedAtOfOptions
) {
  const row = data.find((row) => isMatch(id, runIdOf(row, database)))

  return row?.variables[variable]?.computed_at ?? null
}
