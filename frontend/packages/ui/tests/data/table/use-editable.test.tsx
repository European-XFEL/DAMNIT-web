import {
  ApolloClient,
  ApolloLink,
  InMemoryCache,
  Observable,
} from '@apollo/client'
import { useQuery } from '@apollo/client/react'
import { expect, test } from 'vitest'
import { renderHook } from 'vitest-browser-react'

import { setupStore } from '#src/app/store/store'
import { EDITABLE_QUERY } from '#src/data/table/run-values.graphql'
import { useEditable, useEditableRetry } from '#src/data/table/use-editable'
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

type Answer = boolean | null | typeof FAILED | typeof REFUSED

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

test('controls hide when the server refuses the ask', async () => {
  const server = createServer([REFUSED])
  const { result } = await renderHook(
    () => ({
      state: useEditable(PROPOSAL),
      error: useQuery(EDITABLE_QUERY, {
        variables: { proposal: PROPOSAL, proposalNumber: Number(PROPOSAL) },
      }).error,
    }),
    { wrapper: withProviders({ store: setupStore(), client: server.client }) }
  )

  // Read in the render that holds the refusal, so a hidden state from before
  // the answer cannot pass.
  await expect.poll(() => result.current.error).toBeDefined()
  expect(result.current.state).toEqual({ status: 'hidden' })
})
