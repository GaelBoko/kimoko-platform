// End-to-end journeys against a running stack (README.md). Nothing is started here.
import { defineConfig, devices } from "@playwright/test";

const channel = process.env.E2E_CHANNEL;
const hostRules = process.env.E2E_HOST_RULES;
const hostArgs = hostRules === undefined ? [] : [`--host-resolver-rules=${hostRules}`];
const use = {
  ...devices["Desktop Chrome"],
  ...(channel !== undefined && { channel }),
  launchOptions: { args: hostArgs },
  // A worker would answer in place of the network, which the journeys observe.
  serviceWorkers: "block" as const,
};
const PWA = /pwa\.spec\.ts/;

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
    { name: "desktop", testIgnore: PWA, use },
    // The pilot works on phones.
    { name: "mobile", testIgnore: PWA, use: { ...use, viewport: { width: 375, height: 740 } } },
    {
      name: "pwa",
      testMatch: PWA,
      use: {
        ...use,
        serviceWorkers: "allow",
        // `ignoreHTTPSErrors` does not cover the script of a service worker.
        launchOptions: { args: [...hostArgs, "--ignore-certificate-errors"] },
      },
    },
  ],
});
