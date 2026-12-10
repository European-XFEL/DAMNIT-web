import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

import version from '@damnit-frontend/config/vite/version'

// https://vite.dev/config/
export default defineConfig({
  // Keep every font subset a file, so unicode-range decides what downloads.
  build: { assetsInlineLimit: 0 },
  plugins: [react(), version()],
  resolve: {
    alias: {
      // /esm/icons/index.mjs only exports the icons statically, so no separate chunks are created
      '@tabler/icons-react': '@tabler/icons-react/dist/esm/icons/index.mjs',
    },
  },
  server: {
    host: true,
    allowedHosts: true as const,
  },
})
