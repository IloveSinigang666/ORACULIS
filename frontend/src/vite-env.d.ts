/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Backend origin for split deployments (e.g. https://oraculis-api.up.railway.app). Empty = same origin. */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
