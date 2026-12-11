import { defineConfig } from "@playwright/test";

// The unpacked Chromium build (`npm run build:e2e`) in a real browser profile; the test
// starts its own stand-in server (e2e/mock.mjs) on E2E_MOCK_PORT.
export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  workers: 1,
  timeout: 180_000,
  expect: { timeout: 15_000 },
  reporter: "list",
  use: { trace: "off" },
});
