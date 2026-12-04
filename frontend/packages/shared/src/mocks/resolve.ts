import { Kind, parse } from 'graphql'
import { sortBy } from 'lodash-es'

import {
  runNumber,
  shapeMetadata,
  shapePreview,
  shapePreviewRun,
  shapeTableData,
  unmockedOperationError,
  type ExamplePreview,
} from './shape'
import type { RunData, Runs } from './types'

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
}

export type Resolution = {
  resolved: boolean
  body: Record<string, unknown>
}

// A preview asks for many runs at once by aliasing extracted_data per run, with
// the run inlined as a literal. Reading them back means reading the document:
// unlike every other operation here, the runs are not in `variables`. Exported
// because the e2e suite asserts on which runs a preview actually asked for.
export function previewRunFields(query: string) {
  const fields: { alias: string; run: number }[] = []

  for (const definition of parse(query).definitions) {
    if (definition.kind !== Kind.OPERATION_DEFINITION) {
      continue
    }
    for (const selection of definition.selectionSet.selections) {
      if (
        selection.kind !== Kind.FIELD ||
        selection.name.value !== 'extracted_data'
      ) {
        continue
      }
      const run = selection.arguments?.find((arg) => arg.name.value === 'run')
      if (run?.value.kind !== Kind.INT) {
        continue
      }
      fields.push({
        alias: selection.alias?.value ?? selection.name.value,
        run: Number(run.value.value),
      })
    }
  }

  return fields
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
        const ids = variables.ids as
          { proposal: string; run: number }[] | null | undefined
        const runs = ids
          ? data.filter((run) =>
              ids.some(
                (id) => id.proposal === proposal && id.run === runNumber(run)
              )
            )
          : data

        // The API's defaults, so a query that sends no `per_page`, such as
        // SelectedRunQuery, gets the same 10 runs it would from the server.
        const page = (variables.page as number | null | undefined) ?? 1
        const perPage = (variables.per_page as number | null | undefined) ?? 10

        // The API pages in run order, whatever order an example lists them in.
        const pageRuns = sortBy(runs, runNumber).slice(
          (page - 1) * perPage,
          page * perPage
        )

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
        const ids = variables.ids as
          { proposal: string; run: number }[] | undefined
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
            ids.map(({ run }) =>
              source.extractedData({ proposal, run, variable })
            )
          ),
          // Only the data request's preview carries computed_at.
          full ? source.runs(proposal) : { data: [] },
        ])

        return resolved({
          runs: ids.map(({ run }, index) =>
            shapePreviewRun({
              database: proposal,
              proposal,
              run,
              variable,
              cell: {
                preview: shapePreview(saved[index] as ExamplePreview, {
                  full,
                  computedAt: computedAtOf(data, { run, variable }),
                }),
              },
            })
          ),
        })
      }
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
  run: number
  variable: string
}

function computedAtOf(data: RunData[], { run, variable }: ComputedAtOfOptions) {
  return (
    data.find((row) => runNumber(row) === run)?.variables[variable]
      ?.computed_at ?? null
  )
}
