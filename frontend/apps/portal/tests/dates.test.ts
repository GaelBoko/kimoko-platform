import { describe, expect, it } from "vitest";

import { documentDate, folioDate } from "../lib/dates";

describe("documentDate", () => {
  it.each([
    ["1958-03-04", "1958-03-04", "day", "4 mars 1958"],
    ["1931-03-01", "1931-03-31", "month", "mars 1931"],
    ["1958-01-01", "1962-12-31", "year", "1958 – 1962"],
    ["1958-01-01", null, "year", "1958"],
    [null, "1962-12-31", "year", "1962"],
    ["1950-01-01", "1959-12-31", "decade", "années 1950"],
    // An unknown precision claims no more than the year.
    ["1958-03-04", "1958-03-04", null, "1958"],
    [null, null, "undated", null],
  ])("writes %s → %s (%s) as %s", (start, end, precision, expected) => {
    expect(documentDate({ start, end, precision })).toBe(expected);
  });
});

it("writes the date of publication in UTC", () => {
  expect(folioDate("2026-12-04T23:30:00Z")).toEqual({ day: "04", month: "déc. 2026" });
});
