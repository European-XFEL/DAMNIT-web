import { defineConfig, loadEnv, type UserConfig } from 'vite'
import react from '@vitejs/plugin-react'

import version from '@damnit-frontend/config/vite/version'

// https://vite.dev/config/
export default defineConfig(({ mode }): UserConfig => {
  // Resolve base URL

  const { VITE_BASE_URL } = loadEnv(mode, process.cwd())
  const BASE_URL = (VITE_BASE_URL || '/').replace(/\/?$/, '/')

  return {
    base: BASE_URL,
    // Keep every font subset a file, so unicode-range decides what downloads.
    build: { assetsInlineLimit: 0 },
    plugins: [react(), version()],
    resolve: {
      alias: {
        // /esm/icons/index.mjs only exports the icons statically, so no separate chunks are created
        '@tabler/icons-react': '@tabler/icons-react/dist/esm/icons/index.mjs',
      },
    },
  }
})
