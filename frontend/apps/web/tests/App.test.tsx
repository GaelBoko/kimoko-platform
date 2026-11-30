import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { App } from "../src/App";
import "../src/i18n";

describe("App", () => {
  it("shows the product name from the i18n catalogue (app.name)", () => {
    render(<App />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Kimoko");
  });
});
