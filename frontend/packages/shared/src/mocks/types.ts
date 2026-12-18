export type VariableError = { cls: string; message: string }

type VariableValue =
  | { dtype: 'number'; value: number }
  | { dtype: 'string'; value: string }
  | { dtype: 'image'; value: string }
  | { dtype: 'timestamp'; value: number }
  | { dtype: 'array1d'; value: { x: number[]; y: number[] } }

// A variable that failed to compute: no value, an error payload instead. The
// server nulls the value and stores the error class and message, and the table
// renders a status glyph plus a hover card from it.
type VariableFailure = { dtype: 'string'; value: null; error: VariableError }

// `computed_at` is in milliseconds. The example data has none, so the demo
// shows no data age.
type Variable = (VariableValue | VariableFailure) & { computed_at?: number }

type SourceMeta = {
  proposal_number: number
  title: string
  principal_investigator: string
}

type VariableMeta = {
  name: string
  title: string
  description?: string
  tags: string[]
  group?: string
}

type TagMeta = {
  id: number
  name: string
  variables: string[]
}

// `title` is optional because the server omits the one it could not derive: a
// group whose members carry no slash in their titles has nothing to be named by.
type GroupMeta = {
  name: string
  title?: string
}

export type RunId = { proposal: string; run: number }

// `groups` is optional because the example data predates grouping and the
// server sends an empty map for a proposal that uses none.
export type Meta = {
  sources: Record<string, SourceMeta>
  variables: Record<string, VariableMeta>
  runs: number[]
  // Other proposals' runs in the same database, which the API lists after the
  // open proposal's. No example ships any, so only a test adds them.
  guestRuns?: RunId[]
  tags: Record<string, TagMeta>
  groups?: Record<string, GroupMeta>
}

export type RunData = {
  // A guest proposal's run names its proposal. The open proposal's runs have
  // none.
  proposal?: string
  source: {
    ref: string
    run_number: number
  }
  variables: Record<string, Variable>
}

export type Runs = {
  meta: Meta
  data: RunData[]
}
