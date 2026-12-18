import { useMutation } from '@apollo/client/react'
import { useRef } from 'react'

import { DTYPES, VARIABLES } from '#src/constants'

import { writeRunValue } from './run-value-cache'
import {
  SAVE_COMMENT_MUTATION,
  type SaveCommentResult,
  type SaveCommentVariables,
  type SaveResult,
} from './run-values.graphql'
import { runKey } from './table-data.transforms'
import type { RunId } from './table-data.types'
import { commentText } from './user-values'

export type SaveCommentArgs = {
  run: RunId
  text: string
  // The comment as it was when the edit began.
  previous: string
}

// The cell shows the typed text while the save runs, and the stored text if
// the save loses to an edit made meanwhile.
export function useSaveComment(proposal: string) {
  const [mutate] = useMutation<SaveCommentResult, SaveCommentVariables>(
    SAVE_COMMENT_MUTATION
  )
  // A run's save waits for its last one, so the responses reach the cache in
  // the order the server stored them.
  const lastSaves = useRef(new Map<string, Promise<unknown>>())

  const save = async ({
    run,
    text,
    previous,
  }: SaveCommentArgs): Promise<SaveResult> => {
    const { data } = await mutate({
      variables: { proposal, run, text, previous },
      optimisticResponse: {
        save_comment: { saved: true, current: null },
      },
      update: (cache, { data }) => {
        if (!data) {
          return
        }

        const { saved, current } = data.save_comment
        writeRunValue(cache, {
          database: proposal,
          run,
          name: VARIABLES.comment,
          value: saved ? text : commentText(current),
          dtype: DTYPES.string,
          previous,
        })
      },
    })
    if (!data) {
      throw new Error(`No answer to the comment save for run ${run.run}`)
    }

    return data.save_comment
  }

  return (args: SaveCommentArgs): Promise<SaveResult> => {
    const key = runKey(args.run)
    const last = lastSaves.current.get(key) ?? Promise.resolve()
    const next = last.catch(() => undefined).then(() => save(args))
    lastSaves.current.set(key, next)

    return next
  }
}
