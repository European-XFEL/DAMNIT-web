import {
  VIEW_TOOLBAR_HEIGHT,
  VIEW_TOOLBAR_RULE_WIDTH,
} from '#src/components/toolbars/view-toolbar.constants'

export const PLOT_WINDOW_HEADER_HEIGHT = 40
export const PLOT_WINDOW_FOOTER_HEIGHT = 28
export const PLOT_VIEW_PADDING = { x: 20, y: 14 }

export const PLOT_WINDOW_FRAME = {
  width: 2 * PLOT_VIEW_PADDING.x,
  height:
    2 * PLOT_VIEW_PADDING.y +
    PLOT_WINDOW_HEADER_HEIGHT +
    VIEW_TOOLBAR_HEIGHT +
    VIEW_TOOLBAR_RULE_WIDTH +
    PLOT_WINDOW_FOOTER_HEIGHT,
}
