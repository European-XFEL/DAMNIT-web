import { gql } from '@apollo/client'

import type { CellValue, RunId } from './table-data.types'

export const EDITABLE_QUERY = gql`
  query EditableQuery($proposal: String, $proposalNumber: Int!) {
    editable(database: { proposal: $proposal })
    read_only_for_user(proposal_number: $proposalNumber)
  }
`

export type EditableResult = {
  editable: boolean
  // Null while MyMdC cannot say whether the user may write.
  read_only_for_user: boolean | null
}

export type EditableVariables = {
  proposal: string
  proposalNumber: number
}

export const SAVE_COMMENT_MUTATION = gql`
  mutation SaveComment(
    $proposal: String
    $run: RunIdInput!
    $text: String!
    $previous: String
  ) {
    save_comment(
      database: { proposal: $proposal }
      run: $run
      text: $text
      previous: $previous
    ) {
      saved
      current
    }
  }
`

// `saved: false` is a conflict, and `current` holds the value that won it.
export type SaveResult = {
  saved: boolean
  current: CellValue
}

export type SaveCommentResult = {
  save_comment: SaveResult
}

export type SaveCommentVariables = {
  proposal: string
  run: RunId
  text: string
  previous: string
}
