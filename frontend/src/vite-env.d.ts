/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_APP_MODE?: "local" | "production";
  /** Optional loopback-only planner adapter URL (e.g. http://127.0.0.1:3001) if teammates add one. */
  readonly VITE_PLANNER_BASE_URL?: string;
  /** Default board mode on startup (used as "seed_fixture" for static GitHub Pages previews). */
  readonly VITE_DEFAULT_DATA_SOURCE?: "live" | "seed_fixture" | "review_fixture";
  /** Set to "1" on static hosts like GitHub Pages so deep links never 404 on reload. */
  readonly VITE_USE_HASH_ROUTER?: "1";
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
