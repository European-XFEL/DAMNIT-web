import { useCallback } from 'react'
import { useMutation } from '@apollo/client/react'

import { writeComment } from './comment-cache'
import {
  SAVE_COMMENT_MUTATION,
  type SaveCommentResult,
  type SaveCommentVariables,
  type SaveResult,
} from './run-values.graphql'
import type { RunId } from './table-data.types'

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

  return useCallback(
    async ({ run, text, previous }: SaveCommentArgs): Promise<SaveResult> => {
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
          writeComment(cache, {
            database: proposal,
            run,
            text: saved ? text : String(current ?? ''),
          })
        },
      })
      if (!data) {
        throw new Error(`No answer to the comment save for run ${run.run}`)
      }

      return data.save_comment
    },
    [mutate, proposal]
  )
}
