import { ApolloClient, InMemoryCache } from '@apollo/client'
import { times } from 'lodash-es'
import { useLayoutEffect } from 'react'
import { renderHook } from 'vitest-browser-react'
import { describe, expect, onTestFinished, test, vi } from 'vitest'

import { setupStore } from '#src/app/store/store'
import { setProposalPending } from '#src/data/metadata/metadata.slice'
import {
  CACHED_RUNS_QUERY,
  TABLE_DATA_QUERY,
  type TableDataResult,
} from '#src/data/table/table-data.queries'
import { shapePreviewRun } from '@damnit-frontend/shared/mocks'
import { usePreviewPlotData } from '#src/features/plots/hooks/use-preview-plot-data'
import {
  PREVIEW_META,
  writePreviewCells,
} from '#src/features/plots/preview-plot.graphql'
import { countReconnect } from '#src/graphql/live-updates'
import { typePolicies } from '#src/graphql/type-policies'
import { serverCell } from '#tests/support/cells'
import { withProviders } from '#tests/support/render'
import {
  createPreviewServer,
  type CreatePreviewServerOptions,
  type SavedPreview,
} from '#tests/support/previews'

const PROPOSAL = '6996'
const VARIABLE = 'spectrum'

const own = (run: number) => ({ proposal: PROPOSAL, run })

const spectrumFor = (run: number): SavedPreview => ({
  dtype: 'array1d',
  name: VARIABLE,
  data: [run, run + 1],
  dims: ['pulse'],
  coords: { pulse: [0, 1] },
})

const heatmapFor = (run: number): SavedPreview => ({
  dtype: 'array2d',
  name: VARIABLE,
  data: [
    [run, 0],
    [0, run],
  ],
  dims: ['y', 'x'],
  coords: { y: [0, 1], x: [0, 1] },
})

function setup(options: Partial<CreatePreviewServerOptions> = {}) {
  const store = setupStore()
  store.dispatch(setProposalPending(PROPOSAL))
  const server = createPreviewServer({
    proposal: PROPOSAL,
    variable: VARIABLE,
    previewFor: spectrumFor,
    ...options,
  })
  const cache = new InMemoryCache({ typePolicies })
  const client = new ApolloClient({ cache, link: server.link })

  return { server, cache, wrapper: withProviders({ store, client }) }
}

type Preview = ReturnType<typeof usePreviewPlotData>

// A plot of the open proposal's runs
async function renderPreview(
  runs: number[],
  wrapper: ReturnType<typeof withProviders>,
  { enabled = true } = {}
) {
  const { result, rerender, unmount, act } = await renderHook(
    (props) =>
      usePreviewPlotData({
        runs: props!.runs.map(own),
        variable: VARIABLE,
        enabled,
      }),
    { wrapper, initialProps: { runs } }
  )

  return {
    unmount,
    act,
    preview: () => result.current,
    showRuns: (runs: number[]) => rerender({ runs }),
  }
}

type PushCellOptions = {
  run: number
  computedAt: number
}

// A live push of one run's cell, as the subscription writes it.
function pushCell(cache: InMemoryCache, { run, computedAt }: PushCellOptions) {
  const cell = serverCell({
    database: PROPOSAL,
    proposal: PROPOSAL,
    run,
    name: VARIABLE,
    value: run,
    dtype: 'array',
  })
  cache.writeQuery({
    query: TABLE_DATA_QUERY,
    variables: { proposal: PROPOSAL },
    data: {
      runs: [
        {
          __typename: 'DamnitRun',
          database: PROPOSAL,
          proposal: PROPOSAL,
          run,
          cells: [{ ...cell, computed_at: computedAt }],
        },
      ],
    },
  })
}

const tracedRuns = (preview: Preview) =>
  preview.data.traces.map((trace) => trace.z?.name ?? trace.y?.name)

describe('opening a plot', () => {
  test('a line asks every run for its metadata, then draws every run', async () => {
    const { server, wrapper } = setup()

    const { preview } = await renderPreview([1, 2, 3], wrapper)

    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2', 'Run 3'])
    })
    expect(server.requests).toEqual([
      { fields: 'meta', runs: [1, 2, 3] },
      { fields: 'data', runs: [1, 2, 3] },
    ])
    expect(preview().data.traces[0].y?.value).toEqual([1, 2])
  })

  test("a guest proposal's run draws beside the open proposal's run of the same number", async () => {
    const guest = '900485'
    const { wrapper } = setup({
      previewFor: (run, proposal) =>
        proposal === guest
          ? { ...spectrumFor(run), data: [7, 8] }
          : spectrumFor(run),
    })

    const { result } = await renderHook(
      () =>
        usePreviewPlotData({
          runs: [own(1), { proposal: guest, run: 1 }],
          variable: VARIABLE,
          enabled: true,
        }),
      { wrapper }
    )

    await vi.waitFor(() => {
      expect(result.current.data.traces.map((trace) => trace.y?.value)).toEqual(
        [
          [1, 2],
          [7, 8],
        ]
      )
    })
    expect(tracedRuns(result.current)).toEqual(['Run 1', 'p900485 · run 1'])
  })

  // The cache broadcasts the cells' write before the data request settles
  test('a line stays loading until the data it was answered draws', async () => {
    const { wrapper } = setup()
    const renders: { status: string; traces: number }[] = []

    await renderHook(
      () => {
        const { status, data } = usePreviewPlotData({
          runs: [own(1), own(2)],
          variable: VARIABLE,
          enabled: true,
        })
        renders.push({ status, traces: data.traces.length })
      },
      { wrapper }
    )

    await vi.waitFor(() => {
      expect(renders.at(-1)).toEqual({ status: 'ready', traces: 2 })
    })
    expect(renders).not.toContainEqual({ status: 'ready', traces: 0 })
  })

  test("a plot adds none of its runs to the table's run list", async () => {
    const { cache, wrapper } = setup()

    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
    })

    const table = cache.readQuery<TableDataResult>({
      query: CACHED_RUNS_QUERY,
      variables: { proposal: PROPOSAL },
      returnPartialData: true,
    })
    expect(table?.runs ?? []).toEqual([])
  })

  test('a heatmap over many runs fetches the data of the one run it draws', async () => {
    const { server, wrapper } = setup({ previewFor: heatmapFor })

    const { preview } = await renderPreview([4, 5, 6], wrapper)

    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 4'])
    })
    expect(server.dataRequests()).toEqual([[4]])
    expect(preview().singleRun).toEqual({
      kind: 'heatmap',
      run: own(4),
      hiddenCount: 2,
    })
  })

  test('a line over more runs than one request holds draws every run', async () => {
    const { wrapper } = setup()
    const runs = times(120, (index) => index + 1)

    const { preview } = await renderPreview(runs, wrapper)

    await vi.waitFor(() => {
      expect(preview().data.traces).toHaveLength(120)
    })
  })

  test('a disabled preview sends nothing', async () => {
    const { server, wrapper } = setup()

    const disabled = await renderPreview([1, 2], wrapper, { enabled: false })
    // An enabled one draws, so the server would have seen the other's requests
    const enabled = await renderPreview([3], wrapper)
    await vi.waitFor(() => {
      expect(tracedRuns(enabled.preview())).toEqual(['Run 3'])
    })

    expect(disabled.preview().status).toBe('ready')
    expect(server.requests).toEqual([
      { fields: 'meta', runs: [3] },
      { fields: 'data', runs: [3] },
    ])
  })

  test('runs with no such variable say so', async () => {
    const { server, wrapper } = setup({ previewFor: () => undefined })

    const { preview } = await renderPreview([1, 2], wrapper)

    await vi.waitFor(() => {
      expect(preview().unavailable).toBe('missing')
    })
    expect(preview().status).toBe('ready')
    expect(server.dataRequests()).toEqual([])
  })
})

describe('waiting out failed reads', () => {
  test('a run tries again on the retry clock, and after 3 tries is listed while the others draw', async () => {
    const { server, wrapper } = setup({
      fails: ({ run, fields }) => run === 2 && fields === 'data',
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    const { preview } = await renderPreview([1, 2, 3], wrapper)

    // The first try, then one a second later and one two seconds after that
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(2000)
    await vi.advanceTimersByTimeAsync(10)

    expect(server.dataRequests()).toEqual([[1, 2, 3], [2], [2]])
    expect(preview().failedRuns).toEqual([own(2)])
    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 3'])
    expect(preview().status).toBe('ready')
  })

  test('a run that leaves the plot while it waits to try again keeps the plot loading no longer', async () => {
    const { wrapper } = setup({
      fails: ({ run, fields }) => run === 2 && fields === 'data',
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // Run 2's data fails, so it waits for the retry clock
    const { preview, showRuns } = await renderPreview([1, 2], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    expect(tracedRuns(preview())).toEqual(['Run 1'])
    expect(preview().status).toBe('loading')

    // Run 2 leaves the plot before the clock fires
    await showRuns([1])
    await vi.advanceTimersByTimeAsync(10)

    expect(preview().status).toBe('ready')
  })

  test("a heatmap whose first run's data fails 3 times has failed, and asks no other run", async () => {
    const { server, wrapper } = setup({
      previewFor: heatmapFor,
      fails: ({ run, fields }) => run === 4 && fields === 'data',
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    const { preview } = await renderPreview([4, 5, 6], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(2000)
    await vi.advanceTimersByTimeAsync(10)

    expect(server.dataRequests()).toEqual([[4], [4], [4]])
    expect(tracedRuns(preview())).toEqual([])
    expect(preview().failedRuns).toEqual([own(4)])
    expect(preview().status).toBe('failed')
  })

  test('a preview whose every run failed 3 times has failed, and Try again asks again', async () => {
    const { server, wrapper } = setup({ fails: () => true })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // Every try fails
    const { preview } = await renderPreview([1], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(2000)
    await vi.advanceTimersByTimeAsync(10)
    expect(preview().status).toBe('failed')

    // Try again
    preview().retryFailed()
    await vi.advanceTimersByTimeAsync(10)

    expect(
      server.requests.filter(({ fields }) => fields === 'meta')
    ).toHaveLength(4)
  })

  test('a reconnect asks again for a run that failed 3 times', async () => {
    const { server, wrapper } = setup({
      fails: ({ run, fields, asked }) =>
        run === 2 && fields === 'data' && asked <= 3,
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // Run 2 fails 3 times
    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(2000)
    await vi.advanceTimersByTimeAsync(10)
    expect(preview().failedRuns).toEqual([own(2)])

    // The live connection comes back
    countReconnect()
    await vi.advanceTimersByTimeAsync(10)

    expect(server.dataRequests().at(-1)).toEqual([2])
    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
  })

  test('a run whose metadata loads after 2 failed reads still gets 3 tries at its data', async () => {
    const { server, wrapper } = setup({
      fails: ({ run, fields, asked }) =>
        run === 2 && asked <= (fields === 'meta' ? 2 : 1),
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(2000)
    await vi.advanceTimersByTimeAsync(4000)
    await vi.advanceTimersByTimeAsync(10)

    expect(server.dataRequests()).toEqual([[1], [2], [2]])
    expect(preview().failedRuns).toEqual([])
    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
  })

  test('a run whose data never loads stops after 3 tries beside a run whose metadata never loads', async () => {
    const { server, wrapper } = setup({
      fails: ({ run, fields }) =>
        (run === 1 && fields === 'meta') || (run === 2 && fields === 'data'),
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    const { preview } = await renderPreview([1, 2, 3], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(2000)
    await vi.advanceTimersByTimeAsync(4000)
    await vi.advanceTimersByTimeAsync(8000)

    expect(server.dataRequests()).toEqual([[2, 3], [2], [2]])
    expect(
      server.requests.filter(({ fields }) => fields === 'meta')
    ).toHaveLength(3)
    expect(preview().failedRuns).toEqual([own(1), own(2)])
    expect(preview().status).toBe('ready')
  })
})

describe('adding runs to a plot', () => {
  test('a run added while the retry clock runs, whose metadata fails once, is asked again', async () => {
    const { wrapper } = setup({
      fails: ({ run, fields, asked }) =>
        asked === 1 &&
        ((run === 2 && fields === 'data') || (run === 3 && fields === 'meta')),
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // Run 2's data fails, which starts the retry clock
    const { preview, showRuns } = await renderPreview([1, 2], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)

    // Run 3 arrives, and its metadata fails before the clock fires
    await showRuns([1, 2, 3])
    await vi.advanceTimersByTimeAsync(10)

    // The clock fires
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)

    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2', 'Run 3'])
    expect(preview().status).toBe('ready')
  })

  test('a run whose metadata fails in the same render the retry clock fires is asked again', async () => {
    const { wrapper } = setup({
      fails: ({ run, fields, asked }) =>
        asked === 1 &&
        ((run === 2 && fields === 'data') || (run === 3 && fields === 'meta')),
      delayFor: (runs) => (runs.includes(3) ? 1000 : 0),
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // Run 2's data fails, which starts the retry clock
    const { preview, showRuns, act } = await renderPreview([1, 2], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)

    // Run 3's metadata fails just after the clock fires, and act renders both
    // at once. A browser does so when the answer is queued before React renders
    await showRuns([1, 2, 3])
    await act(() => vi.advanceTimersByTimeAsync(1000))

    await vi.advanceTimersByTimeAsync(5000)

    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2', 'Run 3'])
    expect(preview().status).toBe('ready')
  })

  test('a run added to the plot asks the meta request for itself alone, not for runs with metadata or missing before', async () => {
    const { server, wrapper } = setup({
      previewFor: (run) => (run === 2 ? undefined : spectrumFor(run)),
    })

    // Run 1 draws, and run 2 has no such variable
    const { preview, showRuns } = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1'])
    })

    // Run 3 arrives
    await showRuns([1, 2, 3])
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 3'])
    })

    expect(
      server.requests
        .filter(({ fields }) => fields === 'meta')
        .map(({ runs }) => runs)
    ).toEqual([[1, 2], [3]])
  })
})

describe('watching runs change', () => {
  test('a run whose variable is gone by its data request says so, and draws once a push brings it back', async () => {
    let asked = 0
    const { cache, wrapper } = setup({
      // The meta request finds the variable, a reprocess removes it before the
      // data request, and another brings it back
      previewFor: (run) => (++asked === 2 ? undefined : spectrumFor(run)),
    })

    // The variable is gone
    const { preview } = await renderPreview([1], wrapper)
    await vi.waitFor(() => {
      expect(preview().unavailable).toBe('missing')
    })
    expect(preview().status).toBe('ready')

    // A push brings its cell back
    pushCell(cache, { run: 1, computedAt: 5000 })
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1'])
    })
  })

  test('a cell pushed while the meta request is out stays, though the request read its run as missing', async () => {
    // The request reads run 2 before DAMNIT computes it, and later ones find it
    let runTwoReads = 0
    const { server, cache, wrapper } = setup({
      previewFor: (run) => {
        if (run === 2) {
          runTwoReads += 1
          return runTwoReads > 1 ? spectrumFor(run) : undefined
        }

        return spectrumFor(run)
      },
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // The plot opens, and its meta request goes out for both runs
    const { preview } = await renderPreview([1, 2], wrapper)
    expect(server.requests).toEqual([{ fields: 'meta', runs: [1, 2] }])

    // DAMNIT computes run 2 meanwhile, and the push brings its cell
    pushCell(cache, { run: 2, computedAt: 5000 })
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)

    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
  })

  test('a cell pushed while the meta request is out stays, though a late table page rolls its time back', async () => {
    // The request reads run 2 while a reprocess has removed it, and later reads
    // find it computed again
    let runTwoReads = 0
    const { server, cache, wrapper } = setup({
      previewFor: (run) => {
        if (run === 2) {
          runTwoReads += 1
          return runTwoReads > 1 ? spectrumFor(run) : undefined
        }

        return spectrumFor(run)
      },
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // The table holds run 2's cell, and the plot's meta request goes out
    pushCell(cache, { run: 2, computedAt: 5000 })
    const { preview } = await renderPreview([1, 2], wrapper)
    expect(server.requests).toEqual([{ fields: 'meta', runs: [1, 2] }])

    // The push of its new cell lands, and the plot sees it
    const beforePush = preview()
    pushCell(cache, { run: 2, computedAt: 6000 })
    // A frame, not vi.waitFor: that moves the fake clock, which would answer
    // the request before the late table page lands
    await new Promise(requestAnimationFrame)
    expect(preview()).not.toBe(beforePush)

    // A table page read before the reprocess lands, and then the request does
    pushCell(cache, { run: 2, computedAt: 5000 })
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)

    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
  })

  test('a run whose variable is gone is asked once more after a late table page rolls its time back, then says so', async () => {
    const { server, cache, wrapper } = setup({
      previewFor: (run) => (run === 2 ? undefined : spectrumFor(run)),
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // The table holds run 2's pushed cell, and the plot's meta request goes out
    pushCell(cache, { run: 2, computedAt: 6000 })
    const { preview } = await renderPreview([1, 2], wrapper)

    // A table page read before that push lands, and then the request does
    pushCell(cache, { run: 2, computedAt: 5000 })
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)

    expect(server.requests).toEqual([
      { fields: 'meta', runs: [1, 2] },
      { fields: 'meta', runs: [2] },
      { fields: 'data', runs: [1] },
    ])
    expect(tracedRuns(preview())).toEqual(['Run 1'])
    expect(preview().status).toBe('ready')
  })

  test('a cell pushed while the data request is out loads, though the request read its run as missing', async () => {
    // The data request reads run 2 while a reprocess has removed it, and the
    // push of its new cell lands before the response does
    let runTwoReads = 0
    const { cache, wrapper } = setup({
      previewFor: (run) => {
        if (run === 2) {
          runTwoReads += 1
        }
        if (run === 2 && runTwoReads === 2) {
          pushCell(cache, { run: 2, computedAt: 5000 })
          return undefined
        }

        return spectrumFor(run)
      },
    })

    const { preview } = await renderPreview([1, 2], wrapper)

    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
    })
  })

  test('a run with no such variable is asked for its metadata again once a push brings its cell', async () => {
    const computed = new Set([1])
    const { server, cache, wrapper } = setup({
      previewFor: (run) => (computed.has(run) ? spectrumFor(run) : undefined),
    })

    // Run 2 has no such variable yet
    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1'])
    })

    // DAMNIT computes it, and the push brings its cell
    computed.add(2)
    pushCell(cache, { run: 2, computedAt: 5000 })

    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
    })
    expect(
      server.requests
        .filter(({ fields }) => fields === 'meta')
        .map(({ runs }) => runs)
    ).toEqual([[1, 2], [2]])
    expect(preview().status).toBe('ready')
  })

  test("a run whose data another plot's metadata drops is asked for its data again, and draws", async () => {
    const { server, cache, wrapper } = setup()
    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
    })

    // Another plot's meta request finds run 2 retyped, which drops its data
    writePreviewCells(cache, {
      fragment: PREVIEW_META.fragment,
      data: {
        runs: [
          shapePreviewRun({
            database: PROPOSAL,
            proposal: PROPOSAL,
            run: 2,
            variable: VARIABLE,
            cell: {
              preview: {
                __typename: 'PreviewData',
                dtype: 'array2d',
                name: VARIABLE,
                dims: ['y', 'x'],
                shape: [2, 2],
              },
            },
          }),
        ],
      },
    })

    await vi.waitFor(() => {
      expect(server.dataRequests()).toEqual([[1, 2], [2]])
    })
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
    })
    expect(preview().status).toBe('ready')
  })
})

describe('reloading newer data', () => {
  test('a preview dates its data by the newest time fetched over the runs it draws', async () => {
    const { wrapper } = setup({ computedAtFor: (run) => run * 1000 })

    const { preview } = await renderPreview([1, 2], wrapper)

    await vi.waitFor(() => {
      expect(preview().computedAt).toBe(2000)
    })
  })

  test('a plot that opens on data an earlier plot fetched is outdated where a push moved the run on since', async () => {
    const { cache, wrapper } = setup({ computedAtFor: () => 1000 })

    // An earlier plot fetches both runs, then closes
    const first = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(first.preview().data.traces).toHaveLength(2)
    })
    await first.unmount()

    // A push moves run 2's cell on
    pushCell(cache, { run: 2, computedAt: 5000 })

    // A new plot draws the cached data
    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(preview().data.traces).toHaveLength(2)
    })

    expect(preview().outdated).toEqual([own(2)])
    expect(preview().computedAt).toBe(1000)
  })

  test('a push that lands before a new plot watches the cache leaves the run outdated', async () => {
    const { cache, wrapper } = setup({ computedAtFor: () => 1000 })

    // An earlier plot fetches both runs, then closes
    const first = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(first.preview().data.traces).toHaveLength(2)
    })
    await first.unmount()

    // A new plot draws the cached data, and a push lands after its render but
    // before its passive effects, as a response can
    const { result } = await renderHook(
      () => {
        const preview = usePreviewPlotData({
          runs: [own(1), own(2)],
          variable: VARIABLE,
          enabled: true,
        })
        useLayoutEffect(() => {
          pushCell(cache, { run: 2, computedAt: 5000 })
        }, [])

        return preview
      },
      { wrapper }
    )

    await vi.waitFor(() => {
      expect(result.current.outdated).toEqual([own(2)])
    })
  })

  test('a run computed again since its data was fetched is outdated, and Reload fetches it alone', async () => {
    const times = new Map([
      [1, 1000],
      [2, 1000],
    ])
    const { server, cache, wrapper } = setup({
      computedAtFor: (run) => times.get(run) ?? null,
    })

    // Both runs draw
    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(preview().data.traces).toHaveLength(2)
    })

    // A push moves run 2's cell on
    times.set(2, 5000)
    pushCell(cache, { run: 2, computedAt: 5000 })
    await vi.waitFor(() => {
      expect(preview().outdated).toEqual([own(2)])
    })

    // Reload
    preview().reload()

    await vi.waitFor(() => {
      expect(preview().outdated).toEqual([])
    })
    expect(server.dataRequests().at(-1)).toEqual([2])
    expect(preview().computedAt).toBe(5000)
  })

  test('a table page read before a push that lands after it leaves the run outdated, in the plot opened again too', async () => {
    const { cache, wrapper } = setup({ computedAtFor: () => 1000 })

    // Both runs draw
    const { preview, unmount } = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(preview().data.traces).toHaveLength(2)
    })

    // A push moves run 2's cell on
    pushCell(cache, { run: 2, computedAt: 5000 })
    await vi.waitFor(() => {
      expect(preview().outdated).toEqual([own(2)])
    })

    // The table page lands with the time it read before the push, and with run
    // 1 computed again, which shows the page reached the plot
    pushCell(cache, { run: 2, computedAt: 1000 })
    pushCell(cache, { run: 1, computedAt: 3000 })

    await vi.waitFor(() => {
      expect(preview().outdated).toEqual([own(1), own(2)])
    })

    // The plot closes and opens again on the cached data
    await unmount()
    const reopened = await renderPreview([1, 2], wrapper)

    await vi.waitFor(() => {
      expect(reopened.preview().data.traces).toHaveLength(2)
    })
    expect(reopened.preview().outdated).toEqual([own(1), own(2)])
  })

  test('a reload that fails tries again on the retry clock, keeping the old trace meanwhile', async () => {
    const times = new Map([
      [1, 1000],
      [2, 1000],
    ])
    const { server, cache, wrapper } = setup({
      computedAtFor: (run) => times.get(run) ?? null,
      fails: ({ run, fields, asked }) =>
        run === 2 && fields === 'data' && asked === 2,
    })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })

    // Both runs draw, then a push moves run 2's cell on
    const { preview } = await renderPreview([1, 2], wrapper)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    times.set(2, 5000)
    pushCell(cache, { run: 2, computedAt: 5000 })
    await vi.advanceTimersByTimeAsync(10)
    expect(preview().outdated).toEqual([own(2)])

    // Reload, whose first try fails
    preview().reload()
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    expect(tracedRuns(preview())).toEqual(['Run 1', 'Run 2'])
    expect(preview().reloading).toBe(true)

    // The clock fires
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(10)

    expect(server.dataRequests()).toEqual([[1, 2], [2], [2]])
    expect(preview().outdated).toEqual([])
    expect(preview().reloading).toBe(false)
  })

  // Apollo's own write of the response would keep the old cell in the run's
  // cells, so the reload would draw the old data again.
  test('a reload of a displayed run whose variable is gone says so', async () => {
    let gone = false
    let computedAt = 1000
    const { cache, wrapper } = setup({
      previewFor: (run) => (gone ? undefined : spectrumFor(run)),
      computedAtFor: () => computedAt,
    })

    // Run 1 draws
    const { preview } = await renderPreview([1], wrapper)
    await vi.waitFor(() => {
      expect(tracedRuns(preview())).toEqual(['Run 1'])
    })

    // A reprocess moves its cell on, and the next one removes the variable
    computedAt = 5000
    pushCell(cache, { run: 1, computedAt: 5000 })
    await vi.waitFor(() => {
      expect(preview().outdated).toEqual([own(1)])
    })
    gone = true

    // Reload
    preview().reload()

    await vi.waitFor(() => {
      expect(preview().unavailable).toBe('missing')
    })
  })
})

describe('reopening a plot over a cached reason', () => {
  test('a plot opened over a run with a cached reason asks its metadata again, and draws it once it has data', async () => {
    // A context bug made run 2 unsupported, until DAMNIT computed it again
    let fixed = false
    const { server, wrapper } = setup({
      previewFor: (run) =>
        run === 2 && !fixed
          ? {
              __typename: 'PreviewUnavailable',
              reason: 'unsupported',
              detail: null,
            }
          : spectrumFor(run),
    })

    // The first opening caches run 2's reason
    const before = await renderPreview([1, 2], wrapper)
    await vi.waitFor(() => {
      expect(tracedRuns(before.preview())).toEqual(['Run 1'])
    })
    await before.unmount()

    // The next opening shows the old reason while it asks again
    fixed = true
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })
    const { preview } = await renderPreview([2], wrapper)
    expect(server.requests.at(-1)).toEqual({ fields: 'meta', runs: [2] })
    expect(preview().unavailable).toBe('unsupported')
    expect(preview().status).toBe('ready')

    // Run 2 now has data
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    await vi.advanceTimersByTimeAsync(10)
    expect(tracedRuns(preview())).toEqual(['Run 2'])
    expect(server.requests).toEqual([
      { fields: 'meta', runs: [1, 2] },
      { fields: 'data', runs: [1] },
      { fields: 'meta', runs: [2] },
      { fields: 'data', runs: [2] },
    ])
  })

  test('a cached reason whose metadata fails to load again stays, and the plot is not loading', async () => {
    const { server, wrapper } = setup({
      previewFor: () => ({
        __typename: 'PreviewUnavailable',
        reason: 'too_large',
        detail: null,
      }),
      // Only the first opening reads run 1's metadata
      fails: ({ asked }) => asked > 1,
    })

    // The first opening caches run 1's reason
    const before = await renderPreview([1], wrapper)
    await vi.waitFor(() => {
      expect(before.preview().unavailable).toBe('too_large')
    })
    await before.unmount()

    // The next opening's read fails, and waits for the retry clock
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => {
      vi.useRealTimers()
    })
    const { preview } = await renderPreview([1], wrapper)
    await vi.advanceTimersByTimeAsync(10)

    expect(server.requests).toEqual([
      { fields: 'meta', runs: [1] },
      { fields: 'meta', runs: [1] },
    ])
    expect(preview().unavailable).toBe('too_large')
    expect(preview().failedRuns).toEqual([])
    expect(preview().status).toBe('ready')
  })
})
