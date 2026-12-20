/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_APP_MODE?: "local" | "production";
  /** Optional loopback-only planner adapter URL (e.g. http://127.0.0.1:3001) if teammates add one. */
  readonly VITE_PLANNER_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
