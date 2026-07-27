import { defineConfig, devices } from "@playwright/test";

const isStorageE2e = process.env.npm_lifecycle_event === "test:e2e:storage";
const isStagingE2e = process.env.npm_lifecycle_event === "e2e:staging";
const externalE2e = isStorageE2e || isStagingE2e;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: externalE2e ? "http://127.0.0.1:18080" : "http://127.0.0.1:4173",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH }
      : undefined,
    trace: externalE2e ? "off" : "retain-on-failure",
  },
  webServer: externalE2e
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
    {
      name: "staging-chromium",
      grep: /@staging/u,
      use: {
        ...devices["Desktop Chrome"],
        screenshot: "off",
        video: "off",
        trace: "off",
      },
    },
  ],
});
