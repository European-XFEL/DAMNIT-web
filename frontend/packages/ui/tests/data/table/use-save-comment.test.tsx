import {
  ApolloClient,
  ApolloLink,
  InMemoryCache,
  Observable,
} from '@apollo/client'
import { expect, test } from 'vitest'
import { renderHook } from 'vitest-browser-react'

import { setupStore } from '#src/app/store/store'
import {
  TABLE_DATA_QUERY,
  type TableDataResult,
} from '#src/data/table/table-data.queries'
import { useSaveComment } from '#src/data/table/use-save-comment'
import { typePolicies } from '#src/graphql/type-policies'
import { serverCell } from '#tests/support/cells'
import { withProviders } from '#tests/support/render'

const PROPOSAL = '900405'
const RUN = { proposal: PROPOSAL, run: 1 }
const VARIABLES = { proposal: PROPOSAL, page: 1, per_page: 10 }

// Stores every save, and answers the first one last when both are in flight.
function createClient() {
  const delays = [50, 0]
  const link = new ApolloLink(
    () =>
      new Observable((observer) => {
        setTimeout(() => {
          observer.next({
            data: { save_comment: { saved: true, current: null } },
          })
          observer.complete()
        }, delays.shift())
      })
  )
  const cache = new InMemoryCache({ typePolicies })
  cache.writeQuery({
    query: TABLE_DATA_QUERY,
    variables: VARIABLES,
    data: {
      runs: [
        {
          __typename: 'DamnitRun',
          database: PROPOSAL,
          ...RUN,
          cells: [
            serverCell({
              database: PROPOSAL,
              ...RUN,
              name: 'comment',
              value: 'Beam lost',
              dtype: 'string',
            }),
          ],
        },
      ],
    },
  })

  return new ApolloClient({ link, cache })
}

test('a comment saved again before its last save lands shows the newer text', async () => {
  const client = createClient()
  const { result } = await renderHook(() => useSaveComment(PROPOSAL), {
    wrapper: withProviders({ store: setupStore(), client }),
  })
  const saveComment = result.current

  await Promise.all([
    saveComment({ run: RUN, text: 'Beam back', previous: 'Beam lost' }),
    saveComment({
      run: RUN,
      text: 'Beam back at 10:40',
      previous: 'Beam back',
    }),
  ])

  const { runs } = client.cache.readQuery<TableDataResult>({
    query: TABLE_DATA_QUERY,
    variables: VARIABLES,
  })!
  expect(runs[0].cells.map(({ summary }) => summary.value)).toEqual([
    'Beam back at 10:40',
  ])
})
