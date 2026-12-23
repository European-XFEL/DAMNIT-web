import { gql } from '@apollo/client'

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
