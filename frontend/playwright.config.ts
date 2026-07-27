import { defineConfig, devices } from "@playwright/test";

const isStorageE2e = process.env.npm_lifecycle_event === "test:e2e:storage";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: isStorageE2e ? "http://127.0.0.1:18080" : "http://127.0.0.1:4173",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH }
      : undefined,
    trace: isStorageE2e ? "off" : "retain-on-failure",
  },
  webServer: isStorageE2e
    ? undefined
    : {
        command: "npm.cmd run dev -- --host 127.0.0.1 --port 4173",
        url: "http://127.0.0.1:4173/login",
        reuseExistingServer: false,
      },
  projects: [
    {
      name: "desktop-chromium",
      grep: /@desktop/u,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "narrow-chromium",
      grep: /@narrow/u,
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 390, height: 844 },
      },
    },
    {
      name: "storage-chromium",
      grep: /@storage/u,
      use: {
        ...devices["Desktop Chrome"],
        screenshot: "off",
        video: "off",
        trace: "off",
      },
    },
  ],
});
