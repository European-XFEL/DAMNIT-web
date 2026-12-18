import { ApolloClient, ApolloLink, InMemoryCache } from '@apollo/client'
import { expect, test, vi } from 'vitest'

import { readPreviews } from '#src/features/plots/utils/read-previews'
import { PREVIEW_DATA_QUERY_NAME } from '#src/graphql/operation-names'
import { createPriorityLink } from '#src/graphql/priority-link'
import { typePolicies } from '#src/graphql/type-policies'
import { createPreviewServer } from '#tests/support/previews'

const PROPOSAL = '900405'
const VARIABLE = 'xgm'

const OPTIONS = {
  proposal: PROPOSAL,
  fields: 'data' as const,
  runs: ['900405:1', '900405:2'],
  variable: VARIABLE,
}

function createServer() {
  return createPreviewServer({
    proposal: PROPOSAL,
    variable: VARIABLE,
    previewFor: () => ({ dtype: 'array1d', name: VARIABLE, data: [1, 2] }),
  })
}

// One data read at a time, as the app's priority link lets them through.
function createClient(server: ReturnType<typeof createServer>) {
  return new ApolloClient({
    cache: new InMemoryCache({ typePolicies }),
    link: ApolloLink.from([
      createPriorityLink({
        maxActive: 1,
        queuedOperations: [PREVIEW_DATA_QUERY_NAME],
      }),
      server.link,
    ]),
  })
}

test("a closed plot's read leaves another plot's identical read to settle", async () => {
  const server = createServer()
  const client = createClient(server)

  const closed = new AbortController()
  const first = readPreviews(client, { ...OPTIONS, signal: closed.signal })
  const second = readPreviews(client, {
    ...OPTIONS,
    signal: new AbortController().signal,
  })
  await vi.waitFor(() => expect(server.requests).toHaveLength(1))
  closed.abort()

  expect(await first).toBeNull()
  expect(await second).toEqual({
    loaded: ['900405:1', '900405:2'],
    failed: [],
    missing: [],
  })
})

test('a read whose request fails, with its plot open, fails every run', async () => {
  const server = createServer()
  server.goDown()
  const client = createClient(server)

  const settled = await readPreviews(client, {
    ...OPTIONS,
    signal: new AbortController().signal,
  })

  expect(settled).toEqual({
    loaded: [],
    failed: ['900405:1', '900405:2'],
    missing: [],
  })
})
