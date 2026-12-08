// End-to-end journeys against a running stack (README.md). Nothing is started here.
import { defineConfig, devices } from "@playwright/test";

const channel = process.env.E2E_CHANNEL;
const hostRules = process.env.E2E_HOST_RULES;
const use = {
  ...devices["Desktop Chrome"],
  ...(channel !== undefined && { channel }),
  ...(hostRules !== undefined && {
    launchOptions: { args: [`--host-resolver-rules=${hostRules}`] },
  }),
};

export default defineConfig({
  testDir: "./tests",
  // The journeys share two accounts: one at a time.
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "https://app.kimoko.localhost",
    // The development proxy signs its own certificates.
    ignoreHTTPSErrors: true,
    locale: "fr-FR",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use },
    // The pilot works on phones.
    { name: "mobile", use: { ...use, viewport: { width: 375, height: 740 } } },
  ],
});
