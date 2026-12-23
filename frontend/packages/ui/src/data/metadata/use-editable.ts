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
} from './metadata.graphql'

// Hidden where the web cannot save or the user may not, and until the server
// says. Disabled, in place, while the server cannot say whether the user may write.
export type EditState =
  { status: 'enabled' | 'hidden' } | { status: 'disabled'; reason: string }

type Access = 'enabled' | 'hidden' | 'unknown'

// The fields as the server gave them, unset until it answers. An ask that failed
// leaves `read_only_for_user` null, and a refusal is kept apart from that null.
type Answer = {
  editable?: boolean
  read_only_for_user?: boolean | null
  refused: boolean
}

// The clock's last answer. An error reaches only the query that asked, so the
// readers ask nothing and read it here.
const foundAccess = makeVar<(Answer & { proposal: string }) | null>(null)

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

type AnswerOfOptions = {
  data: EditableResult | undefined
  error: ApolloError | undefined
}

function answerOf({ data, error }: AnswerOfOptions): Answer {
  return {
    editable: data?.editable,
    read_only_for_user: error === undefined ? data?.read_only_for_user : null,
    refused: error !== undefined && isRefusal(error),
  }
}

// A refusal wins over the `null` an earlier ask left in the cache.
function accessOf({ editable, read_only_for_user, refused }: Answer): Access {
  // A proposal the web cannot save into hides whatever MyMdC says.
  if (editable === false || refused) {
    return 'hidden'
  }
  if (read_only_for_user === null) {
    return 'unknown'
  }

  return read_only_for_user === false ? 'enabled' : 'hidden'
}

export function useEditable(proposal: string): EditState {
  const found = useReactiveVar(foundAccess)
  const tryShown = useShownAfter(useReactiveVar(asking))
  const access = found?.proposal === proposal ? accessOf(found) : 'hidden'

  if (access === 'unknown') {
    return {
      status: 'disabled',
      reason: `Unable to save: could not check write access. ${describeRetry({ tryShown })}`,
    }
  }

  return { status: access }
}

// One per tab, the one ask for every useEditable. While the server cannot say
// whether the user may write, asks again on the live-updates clock while the tab
// is shown, and at once when shown again.
export function useEditableRetry(proposal: string) {
  const { data, error, refetch } = useQuery<EditableResult, EditableVariables>(
    EDITABLE_QUERY,
    {
      variables: { proposal, proposalNumber: Number(proposal) },
      skip: !proposal,
    }
  )
  const answer = answerOf({ data, error })
  const { editable, read_only_for_user, refused } = answer
  const unknown = accessOf(answer) === 'unknown'
  const shown = useDocumentVisibility() === 'visible'
  const retries = useRef(0)
  const hiddenSinceAsked = useRef(false)
  const [asked, setAsked] = useState(0)

  useEffect(() => {
    foundAccess({ proposal, editable, read_only_for_user, refused })

    return () => {
      foundAccess(null)
    }
  }, [proposal, editable, read_only_for_user, refused])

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
