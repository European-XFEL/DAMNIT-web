import { InMemoryCache } from '@apollo/client'
import { expect, test } from 'vitest'

import { writeRunValue } from '#src/data/table/run-value-cache'
import {
  TABLE_DATA_QUERY,
  type TableDataResult,
} from '#src/data/table/table-data.queries'
import { typePolicies } from '#src/graphql/type-policies'
import { serverCell } from '#tests/support/cells'

const PROPOSAL = '900405'
const VARIABLES = { proposal: PROPOSAL, page: 1, per_page: 10 }

type RunOptions = { comment?: string }

function run(number: number, { comment }: RunOptions = {}) {
  const cell = (name: string, value: unknown, dtype: string) =>
    serverCell({
      database: PROPOSAL,
      proposal: PROPOSAL,
      run: number,
      name,
      value,
      dtype,
    })

  return {
    __typename: 'DamnitRun',
    database: PROPOSAL,
    proposal: PROPOSAL,
    run: number,
    cells: [
      cell('n_trains', 2679, 'number'),
      ...(comment === undefined ? [] : [cell('comment', comment, 'string')]),
    ],
  }
}

function cellsOf(cache: InMemoryCache, number: number) {
  const { runs } = cache.readQuery<TableDataResult>({
    query: TABLE_DATA_QUERY,
    variables: VARIABLES,
  })!
  const cells = runs.find((entry) => entry.run === number)!.cells

  return cells.map(({ name, summary }) => [name, summary.value])
}

test('a saved value replaces the one cached', () => {
  const cache = new InMemoryCache({ typePolicies })
  cache.writeQuery({
    query: TABLE_DATA_QUERY,
    variables: VARIABLES,
    data: { runs: [run(1, { comment: 'Beam lost' })] },
  })

  writeRunValue(cache, {
    database: PROPOSAL,
    run: { proposal: PROPOSAL, run: 1 },
    name: 'comment',
    value: 'Sample moved',
    dtype: 'string',
    previous: 'Beam lost',
  })

  expect(cellsOf(cache, 1)).toEqual([
    ['n_trains', 2679],
    ['comment', 'Sample moved'],
  ])
})

test('a run with no value cached gains the saved one', () => {
  const cache = new InMemoryCache({ typePolicies })
  cache.writeQuery({
    query: TABLE_DATA_QUERY,
    variables: VARIABLES,
    data: { runs: [run(2)] },
  })

  writeRunValue(cache, {
    database: PROPOSAL,
    run: { proposal: PROPOSAL, run: 2 },
    name: 'comment',
    value: 'Dark run',
    dtype: 'string',
    previous: '',
  })

  expect(cellsOf(cache, 2)).toEqual([
    ['n_trains', 2679],
    ['comment', 'Dark run'],
  ])
})

test('a save whose answer lands after a newer push leaves the pushed value', () => {
  const cache = new InMemoryCache({ typePolicies })
  // A colleague's save reached the table by a live push before this answer
  cache.writeQuery({
    query: TABLE_DATA_QUERY,
    variables: VARIABLES,
    data: { runs: [run(1, { comment: 'Beam lost' })] },
  })

  writeRunValue(cache, {
    database: PROPOSAL,
    run: { proposal: PROPOSAL, run: 1 },
    name: 'comment',
    value: 'Sample moved',
    dtype: 'string',
    previous: '',
  })

  expect(cellsOf(cache, 1)).toEqual([
    ['n_trains', 2679],
    ['comment', 'Beam lost'],
  ])
})
