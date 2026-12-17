// The bundle react-plotly.js draws with, so a plot's div belongs to it. Plotly
// ships no types under dist/, so this borrows those of its own entry.
declare module 'plotly.js/dist/plotly' {
  export { default } from 'plotly.js'
}
