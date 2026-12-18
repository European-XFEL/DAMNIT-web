# Patches

Local fixes to third-party packages, applied by pnpm through the
`patchedDependencies` map in `pnpm-workspace.yaml`. A version bump makes
`pnpm install` fail until the patch is regenerated:

```sh
pnpm patch <package>@<version>   # edit the printed directory, then:
pnpm patch-commit <printed-path>
```

The package's `exports` map resolves to `dist/`, so `src/` edits are inert.
Patch both `dist/cjs` and `dist/esm`.

## `@glideapps/glide-data-grid`

### A scrollbar press starts a cell drag

Pressing a scrollbar starts a cell drag, which autoscrolls the grid along the
other axis. The grid's mousedown guard rejects presses past the scroller's
border box, but scrollbars sit inside it, between the client box and the border
box, so a press on one is never rejected. The patch measures the client box.

Still present on upstream `main`, and reported there as
[#1034](https://github.com/glideapps/glide-data-grid/issues/1034), which reaches
the same cause from the other end: the press lands on whatever sits under the
scrollbar. Drop the patch once that is fixed.

The patch only recognizes scrollbars that take layout space. Overlay scrollbars
sit over the client box, so a press on one looks exactly like a press on a cell
and still gets through. Covered by
`apps/app/tests/integration/table/scrollbar-drag.spec.ts`.

### A resize past the last column never says which column was grabbed

`onMouseDownImpl` in `internal/data-grid-dnd` starts a column resize down two
paths. The header path announces the grab through `onColumnResizeStart`; the
out-of-bounds path, which handles a press to the right of the last column, sets
the same state and says nothing. Both then reach the mouse-up handler that
re-sends the resize to every other selected column, so a consumer that uses
`onColumnResizeStart` to tell the grabbed column from the re-sent ones is blind
for one of the two gestures. In the table that let a press beside the last
column resize whatever else was selected: a drag handed the others its width, a
click with no movement collapsed them to the 50px minimum. The patch mirrors the
header path, which already has the bounds it needs.

The press has somewhere to land because the grid is sized to its columns plus
the width of a scrollbar (`data-editor.tsx`, `idealWidth`), whether or not one is
drawn, leaving a strip of dead space beside the last column. Headless Chromium
hides scrollbars, which makes that width zero and the strip disappear, so
`apps/app/tests/integration/table/resize-past-last-column.spec.ts` turns them back on with
`ignoreDefaultArgs: ['--hide-scrollbars']`.

Still present on upstream `main`, and not yet reported there.

### A scrolled grid asks `verticalBorder` about the wrong column

`verticalBorder` is documented as the left-hand border of column `col`, and
`DataEditor` hands the consumer's function a source column, with the row-marker
offset already taken off. Four sites disagree once the grid scrolls
horizontally:

- `drawGridLines` and `drawExtraRowThemes` in
  `internal/data-grid/render/data-grid-render.lines.js` pass `index + 1`, a
  position in the visible window. It parts from the source column by one for
  every column scrolled out on the left, so the table's group edges stay in
  the band and leave the header and the cells. The patch passes
  `c.sourceIndex + 1`.
- `overdrawStickyBoundaries` in the same file and `drawGroups` in
  `data-grid-render.header.js` draw at the freeze edge but ask about the
  first visible scrollable column, which is whatever sits under the pinned
  ones. The pinned edge then comes and goes with the scroll offset. The patch
  asks about the first scrollable column, whose source index is the count of
  sticky columns.

A predicate that only names sticky columns never shows either, since sticky
columns keep their position. Covered by
`apps/app/tests/integration/table/grid-lines-after-scroll.spec.ts`, apart from
`drawExtraRowThemes`, which the table never reaches: no column sets its own
`bgCell`.

Still present on upstream `main`, and not yet reported there.

### Enter right after a keystroke drops the edit

The overlay editor's `onKeyDown` in `internal/data-grid-overlay-editor`
schedules a zero-delay timeout for every key. Only Escape, Enter and Tab set the
shared `customMotion` ref, and the timeout finishes the edit whenever that ref
is set, saving only when its own key was Enter or Tab. So when Enter arrives
before the last letter's timeout has run, as on a busy page, the letter's
timeout runs first, reads Enter's motion and finishes with nothing to save: the
editor closes, the selection moves down, and the typed text is gone. The patch
schedules the timeout only once a key has set the motion.

Still present on upstream `main` (checked 2026-11-30), and not yet reported
there. Covered by `apps/app/tests/integration/table/edit-comment.spec.ts`,
which types and presses Enter at Playwright's speed.

### Backspace on a text cell opens its editor without the last character

`onKeyDown` in `data-editor/data-editor` opens a cell's editor only on a
printable key, with that key as the editor's whole text, and the grid's ref
has no call that opens the editor with other text. A selected Comment cell
draws as a focused input, so Backspace must act as it does in one. The patch
opens a read-write text cell's editor on Backspace, through the same
`reselect`, with the cell's text minus its last character. The table binds
Glide's `delete` to Delete alone, so Backspace reaches this branch on macOS
too.

A feature, not a bug: upstream `main` has no such path (checked 2026-12-18).
Covered by `apps/app/tests/integration/table/edit-comment.spec.ts`.

## `@mantine/core`

The builds sit at the package root, so the patch edits `cjs/` and `esm/`.

### A popover reopened as its fade starts leaves the page anyway

`useTransition` in `components/Transition/use-transition` runs an exit over two
animation frames, and only the second one starts the timer that ends it. A
reopen before that second frame has run clears the timer before it exists and
leaves the pending frame in place, which goes on to start it: the dropdown
leaves the page for a moment and takes focus with it. The patch cancels the
pending frame on every change, as upstream's fix does.

Fixed upstream in 7.17.8 by
[#7773](https://github.com/mantinedev/mantine/pull/7773), which we cannot take:
core 7.17.8 pins `@mantine/hooks` to its own version, and the catalog holds
hooks at 7.17.5 (see the note there). Drop the patch once that hold lifts and
`@mantine/core` reaches 7.17.8. Covered by
`packages/ui/tests/patches/mantine-transition.test.tsx`, which reopens before
the first frame.
