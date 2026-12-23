import { ApolloLink, Observable, type FetchResult } from '@apollo/client'

import {
  shapePreview,
  shapePreviewRun,
  shapeRun,
  type ExamplePreview,
} from '@damnit-frontend/shared/mocks'
import { runKey } from '#src/data/table/table-data.transforms'
import type { RunId } from '#src/data/table/table-data.types'
import type { PreviewUnavailable } from '#src/features/plots/preview-plot.types'
import type { PreviewFields } from '#src/features/plots/utils/preview-runs'
import {
  PREVIEW_DATA_QUERY_NAME,
  PREVIEW_META_QUERY_NAME,
} from '#src/graphql/operation-names'

// A run's preview as the examples save it, the API's old answer, which the mock
// shapes for each request, or a reason it has none, which no example saves.
export type SavedPreview = ExamplePreview | PreviewUnavailable

const FIELDS: Partial<Record<string, PreviewFields>> = {
  [PREVIEW_META_QUERY_NAME]: 'meta',
  [PREVIEW_DATA_QUERY_NAME]: 'data',
}

function shapeSaved(
  saved: SavedPreview,
  options: { full: boolean; computedAt: number | null }
) {
  return '__typename' in saved ? saved : shapePreview(saved, options)
}

export type CreatePreviewServerOptions = {
  proposal: string
  variable: string
  // Undefined for a run with no cell for the variable.
  previewFor: (run: number, proposal: string) => SavedPreview | undefined
  computedAtFor?: (run: number) => number | null
  // Whether this read of the run fails, given how many times it was asked.
  fails?: (read: {
    run: number
    fields: PreviewFields
    asked: number
  }) => boolean
  delayFor?: (runs: number[]) => number
}

// Answers the meta and data requests a moment later, as the API would. A read
// that fails comes back as a null preview with an error.
export function createPreviewServer({
  proposal,
  variable,
  previewFor,
  computedAtFor = () => null,
  fails = () => false,
  delayFor = () => 0,
}: CreatePreviewServerOptions) {
  const requests: { fields: PreviewFields; runs: number[] }[] = []
  const asked = new Map<string, number>()
  let down = false

  const link = new ApolloLink((operation) => {
    const fields = FIELDS[operation.operationName]
    if (fields === undefined) {
      return Observable.of()
    }

    const ids = operation.variables.ids as RunId[]
    const runs = ids.map(({ run }) => run)
    requests.push({ fields, runs })

    return new Observable<FetchResult>((observer) => {
      setTimeout(() => {
        if (down) {
          observer.error(new Error('Failed to fetch'))
          return
        }

        const errors: { message: string; path: (string | number)[] }[] = []
        // Each run comes from the database of the open proposal, and is of its
        // own proposal
        const answered = ids.map(({ proposal: runProposal, run }, index) => {
          const saved = previewFor(run, runProposal)
          // The API keeps a run with no cell for the variable, with no cells
          if (saved === undefined) {
            return shapeRun(
              {},
              { database: proposal, proposal: runProposal, run }
            )
          }

          const key = `${fields}:${runKey({ proposal: runProposal, run })}`
          const count = (asked.get(key) ?? 0) + 1
          asked.set(key, count)
          const failed = fails({ run, fields, asked: count })
          if (failed) {
            errors.push({
              message: 'The preview could not be read',
              path: ['runs', index, 'cells', 0, 'preview'],
            })
          }

          return shapePreviewRun({
            database: proposal,
            proposal: runProposal,
            run,
            variable,
            cell: {
              preview: failed
                ? null
                : shapeSaved(saved, {
                    full: fields === 'data',
                    computedAt: computedAtFor(run),
                  }),
            },
          })
        })

        observer.next({
          data: { runs: answered },
          ...(errors.length && { errors }),
        })
        observer.complete()
      }, delayFor(runs))
    })
  })

  return {
    link,
    requests,
    dataRequests: () =>
      requests
        .filter(({ fields }) => fields === 'data')
        .map(({ runs }) => runs),
    goDown: () => {
      down = true
    },
    comeBack: () => {
      down = false
    },
  }
}
