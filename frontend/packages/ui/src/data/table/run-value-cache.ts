import { gql, type ApolloCache } from '@apollo/client'

import { cellId } from '@damnit-frontend/shared/constants'

import { RUN_FRAGMENT } from './table-data.queries'
import type { CellValue, RunId } from './table-data.types'

const CELL_VALUE_FRAGMENT = gql`
  fragment CellValue on Cell {
    id
    summary {
      value
    }
  }
`

type CachedCellValue = { summary: { value: CellValue } }

type WriteRunValueOptions = {
  database: string
  run: RunId
  name: string
  value: CellValue
  dtype: string
  // The value as it was when the edit began.
  previous: CellValue
}

// Shows a saved value at once, rather than after the next live push. A run
// with no cell for the value yet gains one, as the `cells` merge adds by id.
// A cell that no longer holds `previous` took a newer save from a live push
// meanwhile, which this would hide, so it keeps that.
export function writeRunValue(
  cache: ApolloCache<unknown>,
  { database, run, name, value, dtype, previous }: WriteRunValueOptions
) {
  const { proposal } = run
  const id = cellId({ database, proposal, run: run.run, name })
  const cached = cache.readFragment<CachedCellValue>({
    id: cache.identify({ __typename: 'Cell', id }),
    fragment: CELL_VALUE_FRAGMENT,
  })
  if ((cached?.summary.value ?? '') !== (previous ?? '')) {
    return
  }

  cache.writeFragment({
    fragment: RUN_FRAGMENT,
    data: {
      __typename: 'DamnitRun',
      database,
      proposal,
      run: run.run,
      cells: [
        {
          __typename: 'Cell',
          id,
          name,
          error: null,
          computed_at: Date.now(),
          summary: { __typename: 'CellSummary', value, dtype },
        },
      ],
    },
  })
}
