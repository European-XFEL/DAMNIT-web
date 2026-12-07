import { ApolloClient, InMemoryCache } from '@apollo/client'
import { range } from 'lodash-es'
import { render } from 'vitest-browser-react'
import { expect, onTestFinished, test, vi } from 'vitest'
import { userEvent } from 'vitest/browser'

import { setupStore } from '#src/app/store/store'
import {
  ViewStatusProvider,
  ViewStatusTarget,
} from '#src/components/statuses/view-status'
import { setProposalPending } from '#src/data/metadata/metadata.slice'
import { PLOT_WINDOW_FRAME } from '#src/features/dashboard/dashboard.constants'
import PlotContainer from '#src/features/plots/plot-container'
import { typePolicies } from '#src/graphql/type-policies'
import { writeMetadata } from '#tests/support/apollo'
import {
  createPreviewServer,
  type CreatePreviewServerOptions,
  type SavedPreview,
} from '#tests/support/previews'
import { withProviders } from '#tests/support/render'

const PROPOSAL = '6996'
const VARIABLE = 'xgm'
const RUNS = [1, 2, 3]

const imageFor = (run: number): SavedPreview => ({
  data: `data:image/png;base64,run${run}`,
  name: VARIABLE,
  dtype: 'image',
  attrs: { shape: [4, 4] },
})

const lineFor = (run: number): SavedPreview => ({
  data: [run, run + 1],
  name: VARIABLE,
  dtype: 'array1d',
  dims: ['pulse'],
  coords: { pulse: [0, 1] },
})

const createServer = (
  options: Omit<CreatePreviewServerOptions, 'proposal' | 'variable'>
) => createPreviewServer({ proposal: PROPOSAL, variable: VARIABLE, ...options })

// The retry clock waits a second, then two, and expect.element moves the fake
// clock on as it polls.
function useFakeClock() {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  onTestFinished(() => {
    vi.useRealTimers()
  })
}

async function renderPreview(
  server: ReturnType<typeof createServer>,
  { runs = RUNS } = {}
) {
  const store = setupStore()
  store.dispatch(setProposalPending(PROPOSAL))

  const cache = new InMemoryCache({ typePolicies })
  writeMetadata(cache, {
    proposal: PROPOSAL,
    runs: runs.map((run) => ({ proposal: PROPOSAL, run })),
    variables: {},
  })
  const client = new ApolloClient({ cache, link: server.link })

  // The status bar's items draw into its target, outside the plot.
  return render(
    <ViewStatusProvider>
      <PlotContainer
        plot={{
          source: 'preview',
          variables: [VARIABLE],
          runs: runs.map(String),
        }}
        popupFrame={PLOT_WINDOW_FRAME}
      />
      <ViewStatusTarget />
    </ViewStatusProvider>,
    { wrapper: withProviders({ store, client }) }
  )
}

test('a preview whose runs have no such variable says so', async () => {
  const server = createServer({ previewFor: () => undefined })

  const screen = await renderPreview(server)

  await expect
    .element(screen.getByRole('alert', { name: 'Unable to display the plot' }))
    .toMatchTextContent('None of its runs has this variable.')
})

test('a preview over no run of the proposal says none has data to plot', async () => {
  const server = createServer({ previewFor: imageFor })

  const screen = await renderPreview(server, { runs: [] })

  await expect
    .element(screen.getByRole('alert', { name: 'Unable to display the plot' }))
    .toMatchTextContent('None of its runs has data that can be plotted.')
})

test('a preview too large to plot says so', async () => {
  const server = createServer({
    previewFor: () => ({
      __typename: 'PreviewUnavailable',
      reason: 'too_large',
      detail: '300000000 bytes, over the limit of 268435456',
    }),
  })

  const screen = await renderPreview(server)

  await expect
    .element(screen.getByRole('alert', { name: 'Unable to display the plot' }))
    .toMatchTextContent('Its data is too large to plot.')
})

test('a boolean preview names its value in the scalar notice', async () => {
  // React renders nothing for a bare boolean
  const server = createServer({
    previewFor: () => ({ dtype: 'boolean', name: VARIABLE, data: true }),
  })

  const screen = await renderPreview(server)

  await expect
    .element(screen.getByRole('alert', { name: 'Unable to display the plot' }))
    .toMatchTextContent(
      "The plot can't be displayed because the value is a scalar true."
    )
})

test('a preview whose every run failed 3 times says it failed to load', async () => {
  useFakeClock()
  const server = createServer({ previewFor: imageFor, fails: () => true })

  const screen = await renderPreview(server)

  await expect
    .element(screen.getByRole('alert', { name: 'Unable to load the plot' }))
    .toMatchTextContent('Its data failed to load, after 3 tries.')
})

test('a preview that failed to load displays once Try again finds the server back', async () => {
  useFakeClock()
  const server = createServer({ previewFor: imageFor })
  server.goDown()

  const screen = await renderPreview(server)
  await expect
    .element(screen.getByRole('alert', { name: 'Unable to load the plot' }))
    .toBeVisible()

  // The connection is back
  server.comeBack()
  await screen.getByRole('button', { name: 'Try again' }).click()

  await expect.element(screen.getByRole('img')).toBeVisible()
})

test('Try again keeps its focus while the plot asks for its data again', async () => {
  useFakeClock()
  const server = createServer({ previewFor: imageFor })
  server.goDown()

  const screen = await renderPreview(server)
  const tryAgain = screen.getByRole('button', { name: 'Try again' })
  await expect.element(tryAgain).toBeVisible()
  const sent = server.requests.length

  await tryAgain.click()

  await vi.waitFor(() => {
    expect(server.requests.length).toBeGreaterThan(sent)
  })
  await expect.element(tryAgain).toHaveFocus()
})

test('a run that failed 3 times while the others are displayed shows in the status bar', async () => {
  useFakeClock()
  const server = createServer({
    previewFor: lineFor,
    fails: ({ run, fields }) => run === 2 && fields === 'data',
  })

  const screen = await renderPreview(server)
  const item = screen.getByRole('button', { name: /^Not loaded: 1 run/ })
  await expect.element(item).toBeVisible()

  // The bubble opens on the real clock
  vi.useRealTimers()

  // A tap clicks with no hover first
  ;(item.element() as HTMLElement).click()

  await expect
    .element(screen.getByRole('dialog'))
    .toMatchTextContent('Run 2 failed to load, after 3 tries.')
  await expect
    .element(screen.getByRole('button', { name: 'Try again', exact: true }))
    .toBeVisible()
})

test('Try again in the status bar keeps its focus while the plot asks for the failed run again', async () => {
  useFakeClock()
  const server = createServer({
    previewFor: lineFor,
    fails: ({ run, fields }) => run === 2 && fields === 'data',
  })

  const screen = await renderPreview(server)
  const item = screen.getByRole('button', { name: /^Not loaded: 1 run/ })
  await expect.element(item).toBeVisible()

  // The bubble opens on the real clock, and a tap clicks with no hover first
  vi.useRealTimers()
  ;(item.element() as HTMLElement).click()
  const tryAgain = screen.getByRole('button', {
    name: 'Try again',
    exact: true,
  })
  await expect.element(tryAgain).toBeVisible()
  const sent = server.requests.length

  await tryAgain.click()

  await vi.waitFor(() => {
    expect(server.requests.length).toBeGreaterThan(sent)
  })
  await expect.element(tryAgain).toHaveFocus()
})

test('an image over three runs names the one run it shows in the status bar', async () => {
  const server = createServer({ previewFor: imageFor })

  const screen = await renderPreview(server)
  const item = screen.getByText('Showing: Run 1 only')
  await expect.element(item).toBeVisible()

  await userEvent.hover(item)

  await expect
    .element(screen.getByRole('tooltip'))
    .toHaveTextContent(
      'Images show one run at a time. 2 other runs with data are not shown.'
    )
})

// Plotly's SVG nodes carry no role or text, so no locator counts its traces.
test('a line over 60 runs reads and draws only the first 50', async () => {
  const server = createServer({ previewFor: lineFor })

  const screen = await renderPreview(server, { runs: range(1, 61) })

  await vi.waitFor(() =>
    expect(
      screen.container.querySelectorAll('.scatterlayer .trace')
    ).toHaveLength(50)
  )
  expect(server.requests.flatMap(({ runs }) => runs)).not.toContain(51)
})

test('a preview over 60 runs says in the status bar that it shows the first 50', async () => {
  const server = createServer({ previewFor: lineFor })

  const screen = await renderPreview(server, { runs: range(1, 61) })

  await expect
    .element(screen.getByText('Showing: First 50 of 60 runs'))
    .toBeVisible()
})

test('a preview over 60 runs whose first 50 lack the variable names the cap', async () => {
  const server = createServer({
    previewFor: (run) => (run <= 50 ? undefined : lineFor(run)),
  })

  const screen = await renderPreview(server, { runs: range(1, 61) })

  await expect
    .element(screen.getByRole('alert', { name: 'Unable to display the plot' }))
    .toMatchTextContent('None of the first 50 runs has this variable.')
})
