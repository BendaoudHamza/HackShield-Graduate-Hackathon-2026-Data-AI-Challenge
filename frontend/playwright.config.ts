import { defineConfig, devices } from "@playwright/test";

// The API is mocked in the browser (e2e/mock-api.ts) with real responses
// captured from the core + multimodal API, so these tests only need the
// Next.js dev server. Set PW_BASE_URL to target another running instance.
const baseURL = process.env.PW_BASE_URL ?? "http://localhost:3001";
// Uses the locally installed Google Chrome by default (no browser download).
// PW_CHANNEL="" falls back to Playwright's bundled Chromium (npx playwright install chromium).
const channel = process.env.PW_CHANNEL === "" ? undefined : (process.env.PW_CHANNEL ?? "chrome");

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  // the dev server compiles pages on first hit: keep the load reasonable
  workers: process.env.CI ? 2 : 3,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL,
    trace: "retain-on-failure",
    locale: "fr-FR",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel } },
    { name: "mobile", use: { ...devices["Pixel 7"], channel } },
  ],
  webServer: {
    command: "npm run dev -- -p 3001",
    url: baseURL,
    reuseExistingServer: true,
    timeout: 180_000,
  },
});
