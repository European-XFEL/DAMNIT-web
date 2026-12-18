import { useEffect, useRef, useState } from 'react'
import { makeVar, type ApolloError } from '@apollo/client'
import { useQuery, useReactiveVar } from '@apollo/client/react'
import { useDocumentVisibility } from '@mantine/hooks'

import { describeRetry, spreadRetryDelay } from '#src/graphql/live-updates'
import { useShownAfter } from '#src/hooks/use-shown-after'

import {
  EDITABLE_QUERY,
  type EditableResult,
  type EditableVariables,
} from './run-values.graphql'

// Hidden where the web cannot save or the user may not, and until the server
// says. Disabled, in place, while the server cannot say whether the user may write.
export type EditState =
  { status: 'enabled' | 'hidden' } | { status: 'disabled'; reason: string }

// Whether the tab's one clock is asking again, for every reader's words.
const asking = makeVar(false)

// The server gives a refusal, such as a reader's, its 4xx code. An ask that
// failed otherwise, as when MyMdC or the network is down, leaves it unknown.
export function isRefusal(error: ApolloError) {
  return error.graphQLErrors.some(({ extensions }) => {
    const code = extensions?.code
    return typeof code === 'number' && code >= 400 && code < 500
  })
}

function useEditableQuery(proposal: string) {
  const query = useQuery<EditableResult, EditableVariables>(EDITABLE_QUERY, {
    variables: { proposal, proposalNumber: Number(proposal) },
    skip: !proposal,
  })
  const unknown =
    query.data?.read_only_for_user === null ||
    (query.error !== undefined && !isRefusal(query.error))

  return { ...query, unknown }
}

export function useEditable(proposal: string): EditState {
  const { data, unknown } = useEditableQuery(proposal)
  const tryShown = useShownAfter(useReactiveVar(asking))

  if (unknown && data?.editable !== false) {
    return {
      status: 'disabled',
      reason: `Unable to save: could not check write access. ${describeRetry({ tryShown })}`,
    }
  }
  if (!data?.editable || data.read_only_for_user) {
    return { status: 'hidden' }
  }

  return { status: 'enabled' }
}

// One per tab. While the server cannot say whether the user may write, asks again
// on the live-updates clock while the tab is shown, and at once when shown again.
export function useEditableRetry(proposal: string) {
  const { refetch, unknown } = useEditableQuery(proposal)
  const shown = useDocumentVisibility() === 'visible'
  const retries = useRef(0)
  const hiddenSinceAsked = useRef(false)
  const [asked, setAsked] = useState(0)

  useEffect(() => {
    if (!unknown) {
      retries.current = 0
      return
    }
    if (!shown) {
      hiddenSinceAsked.current = true
      return
    }

    const atOnce = hiddenSinceAsked.current
    const delay = atOnce ? 0 : spreadRetryDelay(retries.current)
    const timer = setTimeout(() => {
      hiddenSinceAsked.current = false
      if (!atOnce) {
        retries.current += 1
      }

      asking(true)
      // An ask that fails stays unknown, and the clock asks again.
      refetch()
        .catch(() => {})
        .finally(() => {
          asking(false)
          setAsked((count) => count + 1)
        })
    }, delay)

    return () => clearTimeout(timer)
  }, [unknown, shown, asked, refetch])
}
