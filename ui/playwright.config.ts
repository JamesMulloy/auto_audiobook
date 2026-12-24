import { defineConfig } from "@playwright/test"
export default defineConfig({
  testDir: "e2e",
  timeout: 90000,
  workers: 1,
  use: {
    headless: true,
    viewport: { width: 1320, height: 840 },
    launchOptions: process.env.CHROMIUM_PATH
      ? { executablePath: process.env.CHROMIUM_PATH }
      : { channel: "msedge" },
  },
})
