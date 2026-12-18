// A plot's run is a token: `5` for the open proposal's run 5, and `900485:5`
// for a guest proposal's, as a plot's address and its runs field write it.
export function runToken(
  run: { proposal: string; run: number },
  openProposal: string
) {
  return run.proposal === openProposal
    ? String(run.run)
    : `${run.proposal}:${run.run}`
}

export function readRunToken(token: string) {
  const [proposal, run] = token.includes(':')
    ? token.split(':')
    : [undefined, token]

  return { proposal, run: Number(run) }
}

export function runIdOfToken(token: string, openProposal: string) {
  const { proposal = openProposal, run } = readRunToken(token)

  return { proposal, run }
}
