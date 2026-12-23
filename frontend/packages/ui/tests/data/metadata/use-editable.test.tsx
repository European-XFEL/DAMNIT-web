import {
  ApolloClient,
  ApolloLink,
  InMemoryCache,
  Observable,
} from '@apollo/client'
import { expect, onTestFinished, test, vi } from 'vitest'
import { renderHook } from 'vitest-browser-react'

import { setupStore } from '#src/app/store/store'
import { useEditable, useEditableRetry } from '#src/data/metadata/use-editable'
import { typePolicies } from '#src/graphql/type-policies'
import { withProviders } from '#tests/support/render'

const PROPOSAL = '6996'

// The API's answers when the access check fails, and when it refuses a reader.
const FAILED = { errors: [{ message: 'Could not verify proposal access' }] }
const REFUSED = {
  errors: [
    {
      message: 'Access to this proposal is forbidden.',
      extensions: { code: 403 },
    },
  ],
}

// The API's answer on a proposal it cannot save into, while MyMdC is down.
const NOT_EDITABLE = { data: { editable: false, read_only_for_user: null } }

type Answer =
  boolean | null | typeof FAILED | typeof REFUSED | typeof NOT_EDITABLE

// Answers each ask with the next of `answers`: a value of `read_only_for_user`
// on a proposal whose files the API can write, or an error.
function createServer(answers: Answer[]) {
  const server = {
    asked: 0,
    client: undefined as unknown as ApolloClient<object>,
  }
  const link = new ApolloLink(
    () =>
      new Observable((observer) => {
        const answer = answers[Math.min(server.asked, answers.length - 1)]
        server.asked += 1
        setTimeout(() => {
          observer.next(
            typeof answer === 'object' && answer !== null
              ? answer
              : { data: { editable: true, read_only_for_user: answer } }
          )
          observer.complete()
        })
      })
  )
  server.client = new ApolloClient({
    link,
    cache: new InMemoryCache({ typePolicies }),
  })

  return server
}

test('controls stay disabled while write access is unknown, and hide once the user turns out a reader', async () => {
  const server = createServer([null, true])
  const { result } = await renderHook(
    () => {
      useEditableRetry(PROPOSAL)
      return useEditable(PROPOSAL)
    },
    { wrapper: withProviders({ store: setupStore(), client: server.client }) }
  )

  // MyMdC fails at load
  await expect
    .poll(() => result.current)
    .toEqual({
      status: 'disabled',
      reason:
        'Unable to save: could not check write access. Trying again within 30\u00a0s.',
    })

  // The clock's first ask, 1 to 2 s on, finds a reader
  await expect
    .poll(() => result.current, { timeout: 4000 })
    .toEqual({ status: 'hidden' })
  expect(server.asked).toBe(2)
})

test('controls stay disabled while the ask for write access fails, and enable once it answers', async () => {
  const server = createServer([FAILED, false])
  const { result } = await renderHook(
    () => {
      useEditableRetry(PROPOSAL)
      return useEditable(PROPOSAL)
    },
    { wrapper: withProviders({ store: setupStore(), client: server.client }) }
  )

  // The ask fails at load
  await expect
    .poll(() => result.current)
    .toEqual({
      status: 'disabled',
      reason:
        'Unable to save: could not check write access. Trying again within 30\u00a0s.',
    })

  // The clock's first ask, 1 to 2 s on, finds a writer
  await expect
    .poll(() => result.current, { timeout: 4000 })
    .toEqual({ status: 'enabled' })
  expect(server.asked).toBe(2)
})

test('the clock asks nothing again on a proposal the web cannot save into', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  onTestFinished(() => {
    vi.useRealTimers()
  })
  const server = createServer([NOT_EDITABLE])
  const { result } = await renderHook(
    () => {
      useEditableRetry(PROPOSAL)
      return useEditable(PROPOSAL)
    },
    { wrapper: withProviders({ store: setupStore(), client: server.client }) }
  )

  // Past the answer and the clock's longest wait, 30 s
  await vi.advanceTimersByTimeAsync(60_000)
  expect(result.current).toEqual({ status: 'hidden' })
  expect(server.asked).toBe(1)
})

test('controls hide once the server refuses an ask made while write access is unknown', async () => {
  const server = createServer([null, REFUSED])
  const { result } = await renderHook(
    () => {
      useEditableRetry(PROPOSAL)
      return useEditable(PROPOSAL)
    },
    { wrapper: withProviders({ store: setupStore(), client: server.client }) }
  )

  // MyMdC fails at load
  await expect
    .poll(() => result.current)
    .toEqual({
      status: 'disabled',
      reason:
        'Unable to save: could not check write access. Trying again within 30\u00a0s.',
    })

  // The clock's first ask, 1 to 2 s on, is refused
  await expect
    .poll(() => result.current, { timeout: 4000 })
    .toEqual({ status: 'hidden' })
  expect(server.asked).toBe(2)
})

test('controls of another proposal than the clock asked about stay hidden', async () => {
  const server = createServer([false])
  const { result } = await renderHook(
    () => {
      useEditableRetry(PROPOSAL)
      return { asked: useEditable(PROPOSAL), other: useEditable('7001') }
    },
    { wrapper: withProviders({ store: setupStore(), client: server.client }) }
  )

  await expect.poll(() => result.current.asked).toEqual({ status: 'enabled' })
  expect(result.current.other).toEqual({ status: 'hidden' })
})
