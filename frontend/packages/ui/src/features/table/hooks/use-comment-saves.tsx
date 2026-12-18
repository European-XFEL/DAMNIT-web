import { ApolloError } from '@apollo/client'
import { notifications } from '@mantine/notifications'

import type { SaveResult } from '#src/data/table/run-values.graphql'
import { isRefusal } from '#src/data/table/use-editable'
import {
  useSaveComment,
  type SaveCommentArgs,
} from '#src/data/table/use-save-comment'
import { commentText } from '#src/data/table/user-values'
import SaveNotice from '#src/features/table/components/save-notice'
import type {
  CommentsEditedOptions,
  UnloadedPaste,
} from '#src/features/table/types/table.types'

const UNDO_SHOWN_FOR = 8000 // ms

function runsOf(edits: Pick<SaveCommentArgs, 'run'>[]) {
  return edits.length === 1 ? `run ${edits[0].run.run}` : `${edits.length} runs`
}

// A batch shows its text only when every run got the same one. Copy takes each
// run's text on a line of its own, so a paste puts them back row by row.
function yoursOf(edits: SaveCommentArgs[]) {
  const texts = edits.map(({ text }) => text)
  return {
    label: 'Yours:',
    text: texts.every((text) => text === texts[0]) ? texts[0] : undefined,
    copyText: texts.join('\n'),
  }
}

type SaveStatus = 'saved' | 'conflict' | 'refused' | 'failed'

// A conflict carries the comment stored meanwhile, which Use mine starts from.
type SettledSave =
  | { status: 'saved' | 'conflict'; stored: string }
  | { status: 'refused' | 'failed' }

// The server gives a refusal, such as a lost edit right, its 4xx code. A save
// that never reached it, or found its store down, has none, and is tried again.
function settledSave(result: PromiseSettledResult<SaveResult>): SettledSave {
  if (result.status === 'fulfilled') {
    const { saved, current } = result.value
    return {
      status: saved ? 'saved' : 'conflict',
      stored: commentText(current),
    }
  }

  const { reason } = result
  return reason instanceof ApolloError && isRefusal(reason)
    ? { status: 'refused' }
    : { status: 'failed' }
}

// One batch of edits, such as a paste over a range, shows one notice of each
// kind, so a paste onto many runs does not stack a notice per run.
async function saveWithNotices(
  saveComment: (edit: SaveCommentArgs) => Promise<SaveResult>,
  edits: SaveCommentArgs[]
) {
  const results = await Promise.allSettled(edits.map(saveComment))
  const saves = results.map(settledSave)
  const withStatus = (status: SaveStatus) =>
    edits.filter((_, index) => saves[index].status === status)

  const refused = withStatus('refused')
  const failed = withStatus('failed')
  const conflicts = edits.flatMap((edit, index) => {
    const save = saves[index]
    return save.status === 'conflict' ? [{ edit, stored: save.stored }] : []
  })
  const replaced = withStatus('saved').filter((edit) => edit.previous !== '')

  if (refused.length !== 0) {
    notifications.show({
      color: 'red',
      title: `The comment of ${runsOf(refused)} was not saved`,
      message: <SaveNotice {...yoursOf(refused)} />,
      autoClose: false,
    })
  }

  if (failed.length !== 0) {
    const id = notifications.show({
      color: 'red',
      title: `The comment of ${runsOf(failed)} was not saved`,
      message: (
        <SaveNotice
          {...yoursOf(failed)}
          actions={[
            {
              label: 'Try again',
              onClick: () => {
                notifications.hide(id)
                void saveWithNotices(saveComment, failed)
              },
            },
          ]}
        />
      ),
      autoClose: false,
    })
  }

  if (conflicts.length !== 0) {
    const mine = conflicts.map(({ edit }) => edit)
    const id = notifications.show({
      title: `The comment of ${runsOf(mine)} changed meanwhile`,
      message: (
        <SaveNotice
          {...yoursOf(mine)}
          actions={[
            {
              label: 'Use mine',
              onClick: () => {
                notifications.hide(id)
                void saveWithNotices(
                  saveComment,
                  conflicts.map(({ edit, stored }) => ({
                    ...edit,
                    previous: stored,
                  }))
                )
              },
            },
          ]}
        />
      ),
      autoClose: false,
    })
  }

  if (replaced.length !== 0) {
    const id = notifications.show({
      title: `The comment of ${runsOf(replaced)} was replaced`,
      message: (
        <SaveNotice
          label="It was:"
          text={replaced.length === 1 ? replaced[0].previous : undefined}
          actions={[
            {
              label: 'Undo',
              onClick: () => {
                notifications.hide(id)
                void saveWithNotices(
                  saveComment,
                  replaced.map(({ run, text, previous }) => ({
                    run,
                    text: previous,
                    previous: text,
                  }))
                )
              },
            },
          ]}
        />
      ),
      autoClose: UNDO_SHOWN_FOR,
    })
  }
}

// Its Copy pastes the lines back in order once the first run's row is on screen.
function notifyUnloaded({ runs, lines }: UnloadedPaste) {
  notifications.show({
    color: 'red',
    title: `The comment of ${runsOf(runs.map((run) => ({ run })))} was not pasted`,
    message: (
      <SaveNotice
        text={`From run ${runs[0].run} on, the rows had not loaded. Scroll there and paste again.`}
        copyText={lines.join('\n')}
      />
    ),
    autoClose: false,
  })
}

export function useCommentSaves(proposal: string) {
  const saveComment = useSaveComment(proposal)

  return (
    edits: SaveCommentArgs[],
    { unloaded }: CommentsEditedOptions = {}
  ) => {
    if (unloaded !== undefined) {
      notifyUnloaded(unloaded)
    }

    return saveWithNotices(saveComment, edits)
  }
}
