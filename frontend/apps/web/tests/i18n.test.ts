import { expect, it } from "vitest";

import i18next from "../src/i18n";

it("carries the French catalogue only, until a screen offers the choice (H-16)", () => {
  expect(i18next.language).toBe("fr");
  expect(i18next.t("app.name")).toBe("Kimoko");
  expect(Object.keys(i18next.store.data)).toEqual(["fr"]);
});
