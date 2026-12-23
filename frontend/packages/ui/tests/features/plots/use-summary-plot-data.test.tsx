import {
  ApolloClient,
  ApolloLink,
  InMemoryCache,
  Observable,
  type FetchResult,
} from '@apollo/client'
import { renderHook } from 'vitest-browser-react'
import { expect, test, vi } from 'vitest'

import { setupStore } from '#src/app/store/store'
import { ALL_RUNS_PAGE_SIZE } from '#src/features/plots/runs-truncation'
import {
  RUN_FRAGMENT,
  TABLE_DATA_QUERY,
} from '#src/data/table/table-data.queries'
import {
  cellsByName,
  indexRunCells,
} from '#src/data/table/table-data.transforms'
import type { Run, RunId, Variable } from '#src/data/table/table-data.types'
import { setProposalPending } from '#src/data/metadata/metadata.slice'
import { useSummaryPlotData } from '#src/features/plots/use-summary-plot-data'
import { countReconnect } from '#src/graphql/live-updates'
import { typePolicies } from '#src/graphql/type-policies'
import { writeMetadata } from '#tests/support/apollo'
import { serverCell } from '#tests/support/cells'
import { withProviders } from '#tests/support/render'

// A rebuild is not visible in the output, so the mock is the only surface the
// memo boundary shows on. The real implementation keeps the plots working.
vi.mock('#src/data/table/table-data.transforms', async (importOriginal) => {
  const actual =
    await importOriginal<
      typeof import('#src/data/table/table-data.transforms')
    >()
  return { ...actual, indexRunCells: vi.fn(actual.indexRunCells) }
})

const PROPOSAL = '6996'
const PLOTTED = ['energy', 'intensity']

const runIdsFor = (runs: number[]): RunId[] =>
  runs.map((run) => ({ proposal: PROPOSAL, run }))

type RunForOptions = { proposal?: string }

// One run as the server sends it, with a value per plotted variable. A guest
// proposal's run names its own proposal, under the open proposal's database.
const runFor = (
  run: number,
  values: Record<string, unknown>,
  { proposal = PROPOSAL }: RunForOptions = {}
) => ({
  __typename: 'DamnitRun',
  database: PROPOSAL,
  proposal,
  run,
  cells: Object.entries(values).map(([name, value]) =>
    serverCell({
      database: PROPOSAL,
      proposal,
      run,
      name,
      value,
      dtype: typeof value === 'string' ? 'string' : 'number',
    })
  ),
})

const numbersFor = (run: number) => ({ energy: run, intensity: run * 10 })

// What a push leaves in the cache: the runs document the hook watches. The
// merge policy accumulates, so a push may carry only the runs that changed.
function writeRuns(cache: InMemoryCache, runs: ReturnType<typeof runFor>[]) {
  cache.writeQuery({
    query: TABLE_DATA_QUERY,
    variables: {
      proposal: PROPOSAL,
      page: 1,
      per_page: ALL_RUNS_PAGE_SIZE,
      names: ['run', ...PLOTTED],
    },
    data: { runs },
  })
}

type SetupOptions = { link?: ApolloLink }

function setup(
  runs: ReturnType<typeof runFor>[],
  variables: Record<string, Variable>,
  { link = new ApolloLink(() => null) }: SetupOptions = {}
) {
  const store = setupStore()
  store.dispatch(setProposalPending(PROPOSAL))

  const cache = new InMemoryCache({ typePolicies })
  writeMetadata(cache, {
    proposal: PROPOSAL,
    runs: runs.map(({ proposal, run }) => ({ proposal, run })),
    variables,
  })
  writeRuns(cache, runs)

  // The hook is cache-and-network, so it does reach the link. The default link
  // emits nothing, leaving the seeded cache as the only source.
  const client = new ApolloClient({ cache, link })

  return { cache, wrapper: withProviders({ store, client }) }
}

const variableFor = (name: string, title?: string): Variable => ({
  name,
  title,
  tags: [],
})

const titled = {
  energy: variableFor('energy', 'Photon energy'),
  intensity: variableFor('intensity', 'Beam intensity'),
}

const renderSummary = (
  runIds: RunId[],
  wrapper: ReturnType<typeof setup>['wrapper']
) =>
  renderHook(
    (props) =>
      useSummaryPlotData({
        runIds: props!.runIds,
        variables: PLOTTED,
        enabled: true,
      }),
    { wrapper, initialProps: { runIds } }
  )

test('charts a point per run from the values in the cache', async () => {
  const { wrapper } = setup(
    [1, 2, 3].map((run) => runFor(run, numbersFor(run))),
    titled
  )

  const { result } = await renderSummary(runIdsFor([1, 2, 3]), wrapper)

  const { traces } = result.current.data!
  expect(traces).toHaveLength(1)
  const [trace] = traces
  expect(trace.x?.value).toEqual([1, 2, 3])
  expect(trace.y?.value).toEqual([10, 20, 30])
  expect(trace.text).toEqual(['Run 1', 'Run 2', 'Run 3'])
  expect(trace.x?.name).toBe('Photon energy')
  expect(trace.y?.name).toBe('Beam intensity')
  expect(result.current.data!.meta.type).toBe('scatter')
})

test("charts a guest proposal's runs as their own trace, named on hover", async () => {
  const GUEST = '5397'
  const { wrapper } = setup(
    [
      runFor(40, numbersFor(40)),
      runFor(40, { energy: 40, intensity: 1744 }, { proposal: GUEST }),
    ],
    titled
  )

  const { result } = await renderSummary(
    [...runIdsFor([40]), { proposal: GUEST, run: 40 }],
    wrapper
  )

  expect(result.current.data!.traces).toMatchObject([
    { name: 'p6996', text: ['Run 40'], y: { value: [400] } },
    { name: 'p5397', text: ['p5397 · run 40'], y: { value: [1744] } },
  ])
})

test('charts only the runs whose plotted variables are all numbers', async () => {
  const { wrapper } = setup(
    [
      runFor(1, numbersFor(1)),
      // Run 2 never produced an intensity, and run 3's energy is a string.
      runFor(2, { energy: 2 }),
      runFor(3, { energy: 'failed', intensity: 30 }),
      runFor(4, numbersFor(4)),
    ],
    titled
  )

  const { result } = await renderSummary(runIdsFor([1, 2, 3, 4]), wrapper)

  // A half-charted run would pair run 4's energy with run 2's intensity and
  // silently shift every point after it.
  const [trace] = result.current.data!.traces
  expect(trace.x?.value).toEqual([1, 4])
  expect(trace.y?.value).toEqual([10, 40])
})

test('falls back to the variable name when it has left the context file', async () => {
  const { wrapper } = setup([runFor(1, numbersFor(1))], {
    energy: variableFor('energy', 'Photon energy'),
  })

  const { result } = await renderSummary(runIdsFor([1]), wrapper)

  // The plot outlives the variable it charts, so an axis with no metadata
  // behind it is labeled by name rather than left blank.
  expect(result.current.data!.meta.x?.name).toBe('Photon energy')
  expect(result.current.data!.meta.y?.name).toBe('intensity')
})

test('reuses the cell index when the runs it charts change but the data does not', async () => {
  const { wrapper } = setup(
    [1, 2, 3].map((run) => runFor(run, numbersFor(run))),
    titled
  )

  const { result, rerender } = await renderSummary(
    runIdsFor([1, 2, 3]),
    wrapper
  )
  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].x?.value).toHaveLength(3)
  )

  const builds = vi.mocked(indexRunCells).mock.calls.length

  // Deselecting a run hands the hook a new array without touching the cache.
  await rerender({ runIds: runIdsFor([1, 2]) })

  expect(result.current.data!.traces[0].x?.value).toEqual([1, 2])
  // Rebuilding here walks every run in the proposal to arrive at the same map.
  expect(vi.mocked(indexRunCells).mock.calls.length).toBe(builds)
})

test('recharts when a deferred value lands on a run it already charts', async () => {
  const { wrapper, cache } = setup(
    [1, 2].map((run) => runFor(run, numbersFor(run))),
    titled
  )

  const { result } = await renderSummary(runIdsFor([1, 2]), wrapper)
  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].y?.value).toEqual([10, 20])
  )

  // The fill carries run 2 alone, so which runs are cached never changes.
  writeRuns(cache, [runFor(2, { energy: 2, intensity: 999 })])

  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].y?.value).toEqual([10, 999])
  )
})

// Answers every request with `runs`, which a test replaces to model values
// changing on the server, and counts them. `holdFirst` never answers the first.
function createServer(
  runs: ReturnType<typeof runFor>[],
  { holdFirst = false } = {}
) {
  const link = new ApolloLink((): Observable<FetchResult> => {
    server.requests += 1
    if (holdFirst && server.requests === 1) {
      return new Observable(() => {})
    }
    return Observable.of({ data: { runs: server.runs } })
  })
  const server = { link, runs, requests: 0 }
  return server
}

type PanelValueOptions = { run: number; name: string }

// Reads a value through the run, as the run panel does: an overwrite drops the
// run's link to a cell but leaves the cell itself in the cache.
function panelValue(cache: InMemoryCache, { run, name }: PanelValueOptions) {
  const entry = cache.readFragment<Run>({
    fragment: RUN_FRAGMENT,
    id: cache.identify({
      __typename: 'DamnitRun',
      database: PROPOSAL,
      proposal: PROPOSAL,
      run,
    }),
  })

  return cellsByName(entry?.cells ?? []).get(name)?.summary.value
}

test('asks again for every run after live updates reconnect', async () => {
  const runs = [1, 2].map((run) => runFor(run, numbersFor(run)))
  const server = createServer(runs)
  const { wrapper } = setup(runs, titled, { link: server.link })
  const { result } = await renderSummary(runIdsFor([1, 2]), wrapper)
  await vi.waitFor(() => expect(server.requests).toBe(1))

  // Run 2 changes while live updates are down, so no push carries it.
  server.runs = [runs[0], runFor(2, { energy: 2, intensity: 999 })]
  countReconnect()

  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].y?.value).toEqual([10, 999])
  )
})

test('a reload after a reconnect keeps the values of variables the plot does not chart', async () => {
  // The table loaded `n_trains` too, and the server answers the plot with only
  // what it charts.
  const runs = [1, 2].map((run) =>
    runFor(run, { ...numbersFor(run), n_trains: run * 100 })
  )
  const server = createServer([1, 2].map((run) => runFor(run, numbersFor(run))))
  const { cache, wrapper } = setup(runs, titled, { link: server.link })
  const { result } = await renderSummary(runIdsFor([1, 2]), wrapper)
  await vi.waitFor(() => expect(server.requests).toBe(1))

  // Run 2 changes while live updates are down. Its new intensity is the sign
  // that the reload has landed: the panel reads 200 before it too.
  server.runs = [server.runs[0], runFor(2, { energy: 2, intensity: 999 })]
  countReconnect()
  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].y?.value).toEqual([10, 999])
  )

  expect(panelValue(cache, { run: 2, name: 'n_trains' })).toBe(200)
})

test('asks again after a reconnect while its first request is still unanswered', async () => {
  const runs = [1, 2].map((run) => runFor(run, numbersFor(run)))
  const server = createServer(runs, { holdFirst: true })
  const { wrapper } = setup(runs, titled, { link: server.link })
  const { result } = await renderSummary(runIdsFor([1, 2]), wrapper)
  await vi.waitFor(() => expect(server.requests).toBe(1))

  // Live updates come back before the API has answered the plot.
  server.runs = [runs[0], runFor(2, { energy: 2, intensity: 999 })]
  countReconnect()

  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].y?.value).toEqual([10, 999])
  )
})

test('asks for its runs once when opened after an earlier reconnect', async () => {
  countReconnect()
  const runs = [1, 2].map((run) => runFor(run, numbersFor(run)))
  // The server holds a newer run 2, which the chart shows once it has answered.
  const server = createServer([
    runs[0],
    runFor(2, { energy: 2, intensity: 999 }),
  ])
  const { wrapper } = setup(runs, titled, { link: server.link })

  const { result } = await renderSummary(runIdsFor([1, 2]), wrapper)
  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].y?.value).toEqual([10, 999])
  )

  expect(server.requests).toBe(1)
})

test('asks for its runs once when shown after a reconnect while hidden', async () => {
  const runs = [1, 2].map((run) => runFor(run, numbersFor(run)))
  // The server holds a newer run 2, which the chart shows once it has answered.
  const server = createServer([
    runs[0],
    runFor(2, { energy: 2, intensity: 999 }),
  ])
  const { wrapper } = setup(runs, titled, { link: server.link })
  const { result, rerender } = await renderHook(
    (props) =>
      useSummaryPlotData({
        runIds: runIdsFor([1, 2]),
        variables: PLOTTED,
        enabled: props!.enabled,
      }),
    { wrapper, initialProps: { enabled: false } }
  )

  // Live updates reconnect while the plot is hidden
  countReconnect()
  expect(result.current.data).toBeNull()

  // The plot shows
  await rerender({ enabled: true })
  await vi.waitFor(() =>
    expect(result.current.data!.traces[0].y?.value).toEqual([10, 999])
  )

  expect(server.requests).toBe(1)
})
