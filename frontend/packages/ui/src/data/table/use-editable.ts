import { useQuery } from '@apollo/client/react'

import {
  EDITABLE_QUERY,
  type EditableResult,
  type EditableVariables,
} from './run-values.graphql'

// Read-only until the server says otherwise, and when it cannot be asked.
export function useEditable(proposal: string): boolean {
  const { data } = useQuery<EditableResult, EditableVariables>(EDITABLE_QUERY, {
    variables: { proposal },
    skip: !proposal,
  })

  return data?.editable ?? false
}
