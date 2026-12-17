import { times } from 'lodash-es'
import { expect, test } from 'vitest'

import {
  MockDataNotFound,
  createTableViews,
  resolveOperation,
  type MockDataSource,
  type RunData,
} from '@damnit-frontend/shared/mocks'

const PROPOSAL = '1234'

// Thirteen runs, as in the xpcs example, so ten fit on the first page. Listed
// newest first, so a page that skips sorting shows the wrong runs.
const RUNS: RunData[] = times(13, (index) => ({
  source: { ref: 'raw', run_number: 13 - index },
  variables: {},
}))

const source: MockDataSource = {
  runs: async () => ({
    meta: { sources: {}, variables: {}, runs: [], tags: {} },
    data: RUNS,
  }),
  extractedData: async () => {
    throw new MockDataNotFound()
  },
  proposalMetadata: async () => [],
  tableViews: createTableViews(),
}

async function resolveRuns(
  operationName: string,
  variables: Record<string, unknown>
) {
  const { body } = await resolveOperation(operationName, {
    variables: { proposal: PROPOSAL, ...variables },
    source,
  })
  const { runs } = body.data as { runs: { run: number }[] }

  return runs.map((run) => run.run)
}

test('page 2 of 13 runs at 10 per page holds the last 3', async () => {
  const runs = await resolveRuns('TableDataQuery', { page: 2, per_page: 10 })

  expect(runs).toEqual([11, 12, 13])
})

test('a query that sends no page gets the first 10 runs', async () => {
  const runs = await resolveRuns('TableDataQuery', {})

  expect(runs).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
})

test('a preview query that asks for no runs is reported as unmocked', async () => {
  const { resolved } = await resolveOperation('PreviewMetaQuery', {
    variables: { proposal: PROPOSAL, variable: 'spectrum' },
    source,
  })

  expect(resolved).toBe(false)
})

test('ids narrow the runs before paging', async () => {
  const ids = [12, 13].map((run) => ({ proposal: PROPOSAL, run }))
  const runs = await resolveRuns('SelectedRunQuery', { ids })

  expect(runs).toEqual([12, 13])
})

test('a view change merges into what the next read of the view returns', async () => {
  const views = { ...source, tableViews: createTableViews() }
  const change = (patch: unknown) =>
    resolveOperation('ChangeTableViewMutation', {
      variables: { proposal: PROPOSAL, patch },
      source: views,
    })

  await change({ columnSizing: { run: 80, energy: 120 } })
  await change({ columnSizing: { run: null }, columnOrder: ['energy'] })
  const { body } = await resolveOperation('TableViewQuery', {
    variables: { proposal: PROPOSAL },
    source: views,
  })

  expect(body.data).toEqual({
    default_view: {
      __typename: 'View',
      layout: { columnSizing: { energy: 120 }, columnOrder: ['energy'] },
      last_change_id: 2,
    },
  })
})
