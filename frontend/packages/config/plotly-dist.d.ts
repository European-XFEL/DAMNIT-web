// The bundle react-plotly.js draws with, so a plot's div belongs to it. Only
// the part we call is typed: @types/plotly.js types the package's own entry.
declare module 'plotly.js/dist/plotly' {
  const Plotly: {
    Plots: { resize(root: HTMLElement): Promise<HTMLElement> }
  }
  export default Plotly
}
