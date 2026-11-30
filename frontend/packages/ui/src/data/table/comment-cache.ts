import { gql, type ApolloCache } from '@apollo/client'

import { DTYPES, VARIABLES } from '#src/constants'

import type { RunId } from './table-data.types'

// A run without a comment has no comment cell yet, so the write adds one to
// the run's cells, which the `cells` merge adds by identity.
const RUN_COMMENT_FRAGMENT = gql`
  fragment RunComment on DamnitRun {
    cells {
      id
      name
      error {
        message
        cls
      }
      computed_at
      summary {
        value
        dtype
      }
    }
  }
`

type WriteCommentOptions = {
  database: string
  run: RunId
  text: string
}

// Shows a saved comment at once, rather than after the next live push.
export function writeComment(
  cache: ApolloCache<unknown>,
  { database, run, text }: WriteCommentOptions
) {
  const { proposal } = run
  cache.writeFragment({
    id: cache.identify({
      __typename: 'DamnitRun',
      database,
      proposal,
      run: run.run,
    }),
    fragment: RUN_COMMENT_FRAGMENT,
    data: {
      __typename: 'DamnitRun',
      cells: [
        {
          __typename: 'Cell',
          id: `${database}:${proposal}:${run.run}:${VARIABLES.comment}`,
          name: VARIABLES.comment,
          error: null,
          computed_at: Date.now(),
          summary: {
            __typename: 'CellSummary',
            value: text,
            dtype: DTYPES.string,
          },
        },
      ],
    },
  })
}
