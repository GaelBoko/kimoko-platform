import { describe, expect, it } from "vitest";

import { dateFormat } from "../src/dateFormat";

describe("date formats (F10)", () => {
  it("builds one format per language and options, whatever the number of rows", () => {
    const options = { dateStyle: "long" } as const;
    expect(dateFormat("fr", options)).toBe(dateFormat("fr", { dateStyle: "long" }));
    expect(dateFormat("fr", options)).not.toBe(dateFormat("en", options));
    expect(dateFormat("fr", options)).not.toBe(dateFormat("fr", { dateStyle: "medium" }));
  });

  it("formats like Intl does", () => {
    const date = new Date("2026-12-09T10:00:00Z");
    expect(dateFormat("fr", { dateStyle: "long", timeZone: "UTC" }).format(date)).toBe(
      "9 décembre 2026",
    );
  });
});
