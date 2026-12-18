const ELLIPSIS = '\u2026'

type FitTextOptions = {
  // The width the text may take, in px.
  width: number
  measure: (text: string) => number
}

// The text a cell draws: its first line, ended in an ellipsis when the text
// does not fit or has more lines. The hover card shows a text it changes.
export function fitText(text: string, { width, measure }: FitTextOptions) {
  const [first, ...rest] = text.split(/\r\n|\r|\n/)
  if (rest.length === 0 && measure(first) <= width) {
    return text
  }

  // The most letters that still fit beside the ellipsis, found by bisection,
  // since each measure is a canvas call.
  const letters = Array.from(first)
  const fits = (count: number) =>
    measure(letters.slice(0, count).join('') + ELLIPSIS) <= width
  let low = 0
  let high = letters.length
  while (low < high) {
    const middle = Math.ceil((low + high) / 2)
    if (fits(middle)) {
      low = middle
    } else {
      high = middle - 1
    }
  }

  return letters.slice(0, low).join('') + ELLIPSIS
}
