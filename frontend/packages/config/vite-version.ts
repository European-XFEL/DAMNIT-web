import { execFileSync } from 'node:child_process'

function readVersion() {
  return (
    process.env.DAMNIT_WEB_VERSION ||
    execFileSync(
      'git',
      ['describe', '--tags', '--match', '[0-9]*.[0-9]*.[0-9]*', '--always'],
      { encoding: 'utf8' }
    ).trim()
  )
}

// This package does not depend on vite, so the plugin writes out the argument
// types it reads in place of vite's Plugin and ConfigEnv.
export default function version() {
  return {
    name: 'damnit-version',
    // vite preview serves the built index.html, so it needs no version.
    apply: (_config: unknown, env: { isPreview?: boolean }) => !env.isPreview,
    config: () => ({
      define: {
        'import.meta.env.VITE_VERSION': JSON.stringify(readVersion()),
      },
    }),
  }
}
