import {
  ApolloLink,
  Observable,
  type FetchResult,
  type NextLink,
  type Observer,
  type Operation,
} from '@apollo/client'
import { getMainDefinition } from '@apollo/client/utilities'
import { sortedLastIndexBy } from 'lodash-es'

type PendingOperation = {
  rank: number
  execute: () => Observable<FetchResult>
  observer: Observer<FetchResult>
  subscription?: { unsubscribe: () => void }
}

type CreatePriorityLinkOptions = {
  // How many queued operations may run at once.
  maxActive?: number
  // Operation names that wait their turn behind the active limit, in the order
  // they take a free slot. Everything else passes straight through; the caller
  // decides which operations are heavy enough to throttle.
  queuedOperations?: string[]
}

export const createPriorityLink = ({
  maxActive = 3,
  queuedOperations = [],
}: CreatePriorityLinkOptions = {}) => {
  const pendingOperations: PendingOperation[] = []
  const activeOperations: Set<PendingOperation> = new Set()

  const processNextOperation = () => {
    while (activeOperations.size < maxActive && pendingOperations.length > 0) {
      const nextOperation = pendingOperations.shift()
      if (!nextOperation) {
        break
      }

      // The slot is held until the operation terminates, not until its first
      // payload: one answering incrementally emits `next` with its request open.
      activeOperations.add(nextOperation)
      nextOperation.subscription = nextOperation.execute().subscribe({
        next: (response) => {
          nextOperation.observer.next?.(response)
        },
        // Freeing the slot in `finally`, so the queue drains whatever the
        // downstream handler does.
        error: (error) => {
          activeOperations.delete(nextOperation)
          try {
            nextOperation.observer.error?.(error)
          } finally {
            processNextOperation()
          }
        },
        complete: () => {
          activeOperations.delete(nextOperation)
          try {
            nextOperation.observer.complete?.()
          } finally {
            processNextOperation()
          }
        },
      })
    }
  }

  return new ApolloLink((operation: Operation, forward: NextLink) => {
    const definition = getMainDefinition(operation.query)
    const operationName =
      operation.operationName ||
      (definition.kind === 'OperationDefinition' && definition.name?.value) ||
      ''

    return new Observable((observer) => {
      const rank = queuedOperations.indexOf(operationName)
      if (rank === -1) {
        const subscription = forward(operation).subscribe({
          next: (response) => {
            observer.next(response)
          },
          error: (error) => {
            observer.error(error)
          },
          complete: () => {
            observer.complete()
          },
        })
        return () => subscription.unsubscribe()
      }

      const pending: PendingOperation = {
        rank,
        execute: () => forward(operation) as Observable<FetchResult>,
        observer,
      }
      // Behind the others of its rank, so each rank keeps its own order.
      const position = sortedLastIndexBy(pendingOperations, pending, 'rank')
      pendingOperations.splice(position, 0, pending)
      processNextOperation()

      // Nobody is waiting for this any more: the page that asked for it has
      // scrolled away, or the proposal it belongs to has been left. Without
      // this the request runs to completion regardless, and everything queued
      // behind it waits out an answer with no reader.
      const drop = () => {
        const queuedAt = pendingOperations.indexOf(pending)
        if (queuedAt !== -1) {
          pendingOperations.splice(queuedAt, 1)
          return
        }

        const wasActive = activeOperations.delete(pending)
        pending.subscription?.unsubscribe()
        if (wasActive) {
          processNextOperation()
        }
      }

      // client.query never unsubscribes, so its caller lets go by aborting the
      // signal it passed in its fetch options.
      const signal: AbortSignal | undefined =
        operation.getContext().fetchOptions?.signal
      const abort = () => {
        drop()
        observer.error(signal?.reason)
      }
      signal?.addEventListener('abort', abort, { once: true })

      return () => {
        signal?.removeEventListener('abort', abort)
        drop()
      }
    })
  })
}
