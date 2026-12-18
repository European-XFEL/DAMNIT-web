import {
  ApolloClient,
  ApolloLink,
  InMemoryCache,
  Observable,
} from '@apollo/client'
import { notifications } from '@mantine/notifications'
import { afterEach, expect, test, vi } from 'vitest'
import { page } from 'vitest/browser'
import { renderHook } from 'vitest-browser-react'

import { setupStore } from '#src/app/store/store'
import type { SaveResult } from '#src/data/table/run-values.graphql'
import { typePolicies } from '#src/graphql/type-policies'
import { useCommentSaves } from '#src/features/table/hooks/use-comment-saves'
import type { SaveCommentArgs } from '#src/data/table/use-save-comment'
import { withProviders } from '#tests/support/render'

const PROPOSAL = '6996'

type SaveVariables = Omit<SaveCommentArgs, 'run'> & { run: { run: number } }

type CreateServerOptions = {
  stored?: Record<number, string>
  failure?: 'refused' | 'unreachable'
}

// Records each comment save, and answers it as the server stored it: saved
// unless the test hands a stored text that differs from the save's previous.
function createServer({ stored = {}, failure }: CreateServerOptions = {}) {
  const comments = { ...stored }
  const saves: SaveVariables[] = []
  const link = new ApolloLink(
    (operation) =>
      new Observable((observer) => {
        const variables = operation.variables as SaveVariables
        saves.push(variables)
        if (failure === 'unreachable') {
          setTimeout(() => {
            observer.error(new TypeError('Failed to fetch'))
          })
          return
        }
        if (failure === 'refused') {
          setTimeout(() => {
            observer.next({
              errors: [
                {
                  message: 'Writing to this proposal is forbidden.',
                  extensions: { code: 403 },
                },
              ],
            })
            observer.complete()
          })
          return
        }

        const now = comments[variables.run.run] ?? variables.previous
        const result: SaveResult =
          now === variables.previous
            ? { saved: true, current: null }
            : { saved: false, current: now }
        comments[variables.run.run] = result.saved ? variables.text : now

        setTimeout(() => {
          observer.next({ data: { save_comment: result } })
          observer.complete()
        })
      })
  )
  const client = new ApolloClient({
    link,
    cache: new InMemoryCache({ typePolicies }),
  })

  return { saves, client }
}

async function renderSaves(server: ReturnType<typeof createServer>) {
  const { result } = await renderHook(() => useCommentSaves(PROPOSAL), {
    wrapper: withProviders({ store: setupStore(), client: server.client }),
  })

  return result.current
}

type EditOptions = { run: number; text: string; previous: string }

function edit({ run, text, previous }: EditOptions): SaveCommentArgs {
  return { run: { proposal: PROPOSAL, run }, text, previous }
}

afterEach(() => {
  notifications.clean()
  vi.restoreAllMocks()
})

test('a comment changed meanwhile is kept, and Use mine saves over it', async () => {
  const server = createServer({ stored: { 12: 'Detector off' } })
  const save = await renderSaves(server)

  // Save over a comment changed meanwhile
  await save([edit({ run: 12, text: 'Beam lost', previous: '' })])
  await expect.element(page.getByText('Beam lost')).toBeVisible()

  // Use mine
  await page.getByRole('button', { name: 'Use mine' }).click()
  await expect
    .poll(() => server.saves.map(({ text, previous }) => [text, previous]))
    .toEqual([
      ['Beam lost', ''],
      ['Beam lost', 'Detector off'],
    ])
})

test('Undo saves back the comment a save replaced', async () => {
  const server = createServer({ stored: { 12: 'Detector off' } })
  const save = await renderSaves(server)

  // Replace a comment
  await save([edit({ run: 12, text: 'Beam lost', previous: 'Detector off' })])
  await expect.element(page.getByText('Detector off')).toBeVisible()

  // Undo
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect
    .poll(() => server.saves.map(({ text, previous }) => [text, previous]))
    .toEqual([
      ['Beam lost', 'Detector off'],
      ['Detector off', 'Beam lost'],
    ])
})

test('a paste onto three runs saves each and shows one notice', async () => {
  const server = createServer({ stored: { 1: 'a', 2: 'b', 3: 'c' } })
  const save = await renderSaves(server)

  await save([
    edit({ run: 1, text: 'Dark run', previous: 'a' }),
    edit({ run: 2, text: 'Dark run', previous: 'b' }),
    edit({ run: 3, text: 'Dark run', previous: 'c' }),
  ])

  expect(server.saves.map(({ run }) => run.run)).toEqual([1, 2, 3])
  await expect
    .element(page.getByText('The comment of 3 runs was replaced'))
    .toBeVisible()
  await expect.element(page.getByRole('button', { name: 'Undo' })).toBeVisible()
  await expect
    .element(page.getByRole('button', { name: 'Undo' }))
    .toHaveLength(1)
})

test('a save the server refuses keeps the text to copy, and offers no Try again', async () => {
  const server = createServer({ failure: 'refused' })
  const save = await renderSaves(server)

  await save([edit({ run: 12, text: 'Beam lost', previous: '' })])

  await expect
    .element(page.getByText('The comment of run 12 was not saved'))
    .toBeVisible()
  await expect.element(page.getByRole('button', { name: 'Copy' })).toBeVisible()
  await expect
    .element(page.getByRole('button', { name: 'Try again' }))
    .not.toBeInTheDocument()
})

test('a save that never reached the server shows the text to copy beside Try again', async () => {
  const writeText = vi
    .spyOn(navigator.clipboard, 'writeText')
    .mockResolvedValue(undefined)
  const server = createServer({ failure: 'unreachable' })
  const save = await renderSaves(server)

  await save([edit({ run: 12, text: 'Beam lost', previous: '' })])
  await expect.element(page.getByText('Beam lost')).toBeVisible()
  await expect
    .element(page.getByRole('button', { name: 'Try again' }))
    .toBeVisible()

  await page.getByRole('button', { name: 'Copy' }).click()
  expect(writeText).toHaveBeenCalledWith('Beam lost')
})

test('a batch of different texts shows none, and copies each on its own line', async () => {
  const writeText = vi
    .spyOn(navigator.clipboard, 'writeText')
    .mockResolvedValue(undefined)
  const server = createServer({ failure: 'refused' })
  const save = await renderSaves(server)

  await save([
    edit({ run: 1, text: 'Dark run', previous: '' }),
    edit({ run: 2, text: 'Beam lost', previous: '' }),
  ])
  await expect
    .element(page.getByText('The comment of 2 runs was not saved'))
    .toBeVisible()
  await expect.element(page.getByText('Yours:')).not.toBeInTheDocument()

  await page.getByRole('button', { name: 'Copy' }).click()
  expect(writeText).toHaveBeenCalledWith('Dark run\nBeam lost')
})

test('a paste past the loaded runs names the first left out, and copies their lines', async () => {
  const writeText = vi
    .spyOn(navigator.clipboard, 'writeText')
    .mockResolvedValue(undefined)
  const server = createServer()
  const save = await renderSaves(server)

  await save([edit({ run: 49, text: 'Dark run', previous: '' })], {
    unloaded: {
      runs: [
        { proposal: PROPOSAL, run: 50 },
        { proposal: PROPOSAL, run: 51 },
      ],
      lines: ['Beam lost', 'Sample moved'],
    },
  })
  expect(server.saves.map(({ run }) => run.run)).toEqual([49])
  await expect
    .element(page.getByText('The comment of 2 runs was not pasted'))
    .toBeVisible()
  await expect
    .element(page.getByText('From run 50 on, the rows had not loaded.'))
    .toBeVisible()

  await page.getByRole('button', { name: 'Copy' }).click()
  expect(writeText).toHaveBeenCalledWith('Beam lost\nSample moved')
})
