// What the built application stores and declares (SECURITY_MODEL.md §16).
import { existsSync } from "node:fs";
import { resolve } from "node:path";

import { resources } from "@kimoko/i18n";
import { describe, expect, it } from "vitest";

import { pwaOptions } from "../pwa";

describe("the cache", () => {
  it("stores no answer of the network, and leaves the switch to the user", () => {
    expect(pwaOptions.strategies).toBe("generateSW");
    expect(pwaOptions.registerType).toBe("prompt");
    expect(pwaOptions.injectRegister).toBe(false);
    for (const option of ["runtimeCaching", "skipWaiting", "clientsClaim"]) {
      expect(pwaOptions.workbox).not.toHaveProperty(option);
    }
  });

  it.each([
    ["/", true],
    ["/documents", true],
    ["/apiculture", true],
    ["/auth/callback?code=a&state=b", true],
    ["/api", false],
    ["/api?a=b", false],
    ["/api/v1/health", false],
    ["/assets/index-old.js", false],
  ])("opens %s with the stored application: %s", (address, stored) => {
    const denied = pwaOptions.workbox.navigateFallbackDenylist.some((rule) => rule.test(address));
    expect(!denied).toBe(stored);
  });
});

it("declares the product name of the catalogue, and icons that exist", () => {
  const { manifest } = pwaOptions;
  expect(manifest.name).toBe(resources.fr.translation.app.name);
  expect(manifest.short_name).toBe(manifest.name);
  expect(manifest.icons.map((icon) => icon.sizes)).toEqual(["192x192", "512x512", "512x512"]);
  for (const { src } of manifest.icons) {
    expect(existsSync(resolve(import.meta.dirname, `../public${src}`)), src).toBe(true);
  }
});
