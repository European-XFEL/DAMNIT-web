import { useEffect, type PropsWithChildren, type RefObject } from 'react'
import { renderHook } from 'vitest-browser-react'
import { describe, expect, test } from 'vitest'
import type { DataEditorRef } from '@glideapps/glide-data-grid'

import { resetProposal } from '#src/app/store/actions'
import type { Rectangle, Scroll } from '#src/features/table/types/table.types'
import { useScrollToView } from '#src/features/table/hooks/use-scroll-to-view'
import { setupStore, type AppStore } from '#src/app/store/store'
import { withStore } from '#tests/support/render'

// A ref whose first getBounds sets the baseline and whose second reports a
// viewport shifted by `delta`, so the hook records `delta` as the saved scroll.
function refScrolledBy(delta: Scroll): RefObject<DataEditorRef> {
  let call = 0
  return {
    current: {
      getBounds: () =>
        call++ === 0 ? { x: 0, y: 0 } : { x: -delta.x, y: -delta.y },
    },
  } as unknown as RefObject<DataEditorRef>
}

const region = { x: 0, y: 0, width: 0, height: 0 } as Rectangle

// Mirrors the app's ProposalWrapper, whose useEffect cleanup resets the store
// when the proposal is left.
function withProposal(store: AppStore) {
  const StoreWrapper = withStore(store)
  return function ProposalTree({ children }: PropsWithChildren) {
    useEffect(() => {
      return () => {
        store.dispatch(resetProposal())
      }
    }, [])

    return <StoreWrapper>{children}</StoreWrapper>
  }
}

describe('useScrollToView', () => {
  test('keeps the scroll position when the table unmounts within a proposal', async () => {
    const store = setupStore()
    const ref = refScrolledBy({ x: 0, y: 40 })
    const { result, act, unmount } = await renderHook(
      () => useScrollToView(ref),
      { wrapper: withStore(store) }
    )

    // Scroll down: the first callback sets the baseline, the second records it.
    await act(() => {
      result.current.onVisibleRegionChanged(region)
      result.current.onVisibleRegionChanged(region)
    })

    // Another view unmounts the Table but keeps the proposal
    await unmount()

    expect(store.getState().table.view.scroll).toEqual({ x: 0, y: 40 })
  })

  test('drops the pending scroll save when the proposal is torn down', async () => {
    const store = setupStore()
    const ref = refScrolledBy({ x: 0, y: 40 })
    const { result, act, unmount } = await renderHook(
      () => useScrollToView(ref),
      { wrapper: withProposal(store) }
    )

    await act(() => {
      result.current.onVisibleRegionChanged(region)
      result.current.onVisibleRegionChanged(region)
    })

    // Leaving the proposal unmounts the wrapper, whose cleanup resets the store
    await unmount()

    expect(store.getState().table.view.scroll).toEqual({ x: 0, y: 0 })
  })
})
