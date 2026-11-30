import { describe, expect, it } from "vitest";

import { defaultLanguage, resources, supportedLanguages } from "./index";

function keys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value).flatMap(([key, child]) =>
    keys(child, prefix ? `${prefix}.${key}` : key),
  );
}

describe("catalogues", () => {
  it("uses French by default (H-16)", () => {
    expect(defaultLanguage).toBe("fr");
    expect(supportedLanguages[0]).toBe("fr");
  });

  it("have exactly the same keys in every language", () => {
    const reference = keys(resources.fr.translation).sort();
    for (const language of supportedLanguages) {
      expect(keys(resources[language].translation).sort()).toEqual(reference);
    }
  });

  it("provide the product name through app.name (CLAUDE.md §0.1)", () => {
    expect(resources.fr.translation.app.name).toBe("Kimoko");
  });
});
