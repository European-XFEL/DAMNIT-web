import path from 'path'
import fs from 'fs'
import https from 'https'

import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type ProxyOptions, type UserConfig } from 'vite'

import version from '@damnit-frontend/config/vite/version'

// https://vite.dev/config/
export default defineConfig(({ command, mode }): UserConfig => {
  const {
    VITE_API,
    VITE_BASE_URL,
    VITE_MTLS_CA,
    VITE_MTLS_CERT,
    VITE_MTLS_KEY,
    VITE_PORT,
  } = loadEnv(mode, process.cwd())

  // Resolve base URL
  const BASE_URL = (VITE_BASE_URL || '/').replace(/\/?$/, '/')
  const withBaseUrl = (path: string) => `${BASE_URL}${path}`
  const withoutBaseUrl = (path: string) =>
    path.replace(new RegExp('^' + BASE_URL), '/')

  const getSslConfig = () => {
    let sslConfig
    if (VITE_MTLS_KEY && VITE_MTLS_CERT && VITE_MTLS_CA) {
      sslConfig = {
        key: fs.readFileSync(path.resolve(__dirname, VITE_MTLS_KEY)),
        cert: fs.readFileSync(path.resolve(__dirname, VITE_MTLS_CERT)),
        ca: fs.readFileSync(path.resolve(__dirname, VITE_MTLS_CA)),
        secureProtocol: 'TLSv1_2_method',
        ciphers: [
          'TLS_ECDHE_ECDSA_WITH_AES_256_CBC_SHA',
          'TLS_ECDHE_ECDSA_WITH_AES_256_GCM_SHA384',
        ].join(':'),
      }
    } else if (VITE_MTLS_KEY || VITE_MTLS_CERT || VITE_MTLS_CA) {
      // If partial mTLS variables are set, that's invalid.
      throw new Error(
        'mTLS configuration is incomplete. Please provide all three: key, cert, and ca.'
      )
    }
    return sslConfig
  }

  const getServerConfig = () => {
    if (!VITE_API) {
      throw new Error('Missing required environment variables: VITE_API')
    }

    const apiURL = new URL(VITE_API)

    const sslConfig = getSslConfig()
    const httpsAgent = sslConfig ? new https.Agent(sslConfig) : undefined

    // If the API server is HTTPS, mTLS configuration is required
    if (apiURL.protocol === 'https:' && !sslConfig) {
      throw new Error('HTTPS API requires mTLS configuration')
    }

    const defaultProxyConfig: ProxyOptions = {
      target: apiURL.origin,
      secure: !!sslConfig,
      changeOrigin: true,
      xfwd: true,
      configure: (_proxy, options) => {
        if (sslConfig) {
          options.agent = httpsAgent
        }
      },
      rewrite: (path) => withoutBaseUrl(path),
    }

    const graphqlProxyConfig: ProxyOptions = {
      ...defaultProxyConfig,
      ws: true,
      configure: (proxy, options) => {
        defaultProxyConfig.configure?.(proxy, options)
        // changeOrigin sends the API's Host, which Strawberry's origin check
        // compares with the browser's Origin. Send the browser's Host, as nginx does.
        proxy.on('proxyReqWs', (proxyReq, req) => {
          if (req.headers.host) {
            proxyReq.setHeader('Host', req.headers.host)
          }
        })
      },
    }

    return {
      host: true,
      port: Number(VITE_PORT) || 5173,
      allowedHosts: true as const,
      proxy: {
        [withBaseUrl('graphql')]: graphqlProxyConfig,
        [withBaseUrl('oauth')]: { ...defaultProxyConfig },
        // Keycloak returns to this address, which the API builds without the
        // base. Deployment redirects it in nginx.
        '/oauth/callback': { ...defaultProxyConfig },
        [withBaseUrl('contextfile')]: { ...defaultProxyConfig },
      },
      https: sslConfig,
    }
  }

  return {
    base: BASE_URL,
    // Keep every font subset a file, so unicode-range decides what downloads.
    build: { assetsInlineLimit: 0 },
    plugins: [react(), version()],
    server: command === 'serve' ? getServerConfig() : undefined,
    resolve: {
      alias: {
        // /esm/icons/index.mjs only exports the icons statically, so no separate chunks are created
        '@tabler/icons-react': '@tabler/icons-react/dist/esm/icons/index.mjs',
      },
    },
  }
})
