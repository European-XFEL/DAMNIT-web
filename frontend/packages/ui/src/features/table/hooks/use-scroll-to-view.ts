import {
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from 'react'
import { debounce } from 'lodash-es'
import { type DataEditorRef } from '@glideapps/glide-data-grid'

import { useAppDispatch, useAppStore } from '#src/app/store/hooks'
import { selectViewScroll } from '#src/features/table/stores/table.selectors'
import { setViewScroll } from '#src/features/table/stores/table.slice'
import type { Rectangle, Scroll } from '#src/features/table/types/table.types'

export function useScrollToView(ref: RefObject<DataEditorRef>) {
  const dispatch = useAppDispatch()
  const store = useAppStore() // Get values from store without watching the changes

  const initialBoundsRef = useRef<Scroll>()
  const [initialScroll] = useState<Scroll>(selectViewScroll(store.getState()))

  // Use a memoized debounced handler
  const setViewScrollDebounced = useMemo(
    () => debounce((scroll: Scroll) => dispatch(setViewScroll(scroll)), 500),
    [dispatch]
  )

  // Flush rather than cancel, so a fast view switch keeps the scroll. A layout
  // cleanup lands the save before the proposal route's resetProposal clears it.
  useLayoutEffect(() => {
    return () => {
      setViewScrollDebounced.flush()
    }
  }, [setViewScrollDebounced])

  // Don't expose the debounced function, wrap it instead
  const onVisibleRegionChanged = useCallback(
    (_: Rectangle) => {
      const bounds = ref.current?.getBounds()
      if (!bounds) {
        // Not rendered yet
        return
      }

      if (!initialBoundsRef.current) {
        initialBoundsRef.current = { x: bounds.x, y: bounds.y }
        return
      }

      const { x: x0, y: y0 } = initialBoundsRef.current
      setViewScrollDebounced({ x: x0 - bounds.x, y: y0 - bounds.y })
    },
    [setViewScrollDebounced, ref]
  )

  return {
    onVisibleRegionChanged,
    scrollX: initialScroll.x,
    scrollY: initialScroll.y,
  }
}
