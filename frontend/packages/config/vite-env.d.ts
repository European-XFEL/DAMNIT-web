// Drops Vite's fallback that types every unknown key as any, so a misspelled
// or undeclared variable fails the typecheck.
interface ViteTypeOptions {
  strictImportMetaEnv: unknown
}

interface ImportMetaEnv {
  readonly VITE_BASE_URL?: string
  // The plugin in vite-version.ts defines it for every app.
  readonly VITE_VERSION: string
  readonly VITE_UMAMI_ENABLED?: string
  readonly VITE_UMAMI_WEBSITE_ID?: string
  readonly VITE_UMAMI_HOST_URL?: string
  readonly VITE_DISABLE_STRICT_MODE?: string
  readonly VITE_APP_URL?: string
  readonly VITE_DEMO_URL?: string
}
