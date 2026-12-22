import { defineConfig, devices } from "@playwright/test";

// The admin UI is tested against a mocked API (page.route), so no backend is needed.
// PW_CHROMIUM_PATH lets a machine with a preinstalled Chromium skip `playwright install`.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: "http://localhost:3100",
    trace: "off",
    launchOptions: process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {},
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npx next dev --port 3100",
    url: "http://localhost:3100/admin/login",
    reuseExistingServer: !process.env.CI,
    timeout: 180_000,
    env: { NEXT_PUBLIC_API_BASE_URL: "http://api.test" },
  },
});
