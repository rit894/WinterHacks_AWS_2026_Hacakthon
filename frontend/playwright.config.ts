import { existsSync } from "node:fs";
import { defineConfig } from "@playwright/test";

const systemChrome = "/usr/bin/google-chrome";
const useSystemChrome = existsSync(systemChrome);

export default defineConfig({
  testDir: "./e2e",
  timeout: 30000,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:5173",
    headless: true,
    launchOptions: useSystemChrome
      ? {
          executablePath: systemChrome,
          args: ["--no-sandbox", "--disable-dev-shm-usage"],
        }
      : undefined,
  },
  webServer: {
    command: "npm run preview -- --host localhost --port 5173 --strictPort",
    url: "http://localhost:5173/app",
    reuseExistingServer: !process.env.CI,
    timeout: 30000,
  },
});
