import { Button } from "@kimoko/ui";
import theme from "@kimoko/ui/theme.css?raw";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

afterEach(cleanup);

const palettes = [...theme.matchAll(/:root \{([^}]*)\}/g)].map(
  ([, block]) =>
    new Map([...(block ?? "").matchAll(/--k-([\w-]+): (#[0-9a-f]{6});/g)].map((m) => [m[1], m[2]])),
);

function luminance(hex: string): number {
  const [r = 0, g = 0, b = 0] = [1, 3, 5].map((start) => {
    const channel = parseInt(hex.slice(start, start + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [high = 0, low = 0] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

// [foreground, background, WCAG AA minimum: 4.5 for text, 3 for control borders]
const PAIRS: [string, string, number][] = [
  ["ink", "paper", 4.5],
  ["ink", "sheet", 4.5],
  ["ink", "late-w", 4.5],
  ["muted", "paper", 4.5],
  ["muted", "sheet", 4.5],
  ["late", "paper", 4.5],
  ["late", "sheet", 4.5],
  ["on-late", "late", 4.5],
  ["on-late", "late-d", 4.5],
  ["ok", "ok-w", 4.5],
  ["on-bar", "bar", 4.5],
  ["bar-muted", "bar", 4.5],
  ["ink", "hover", 4.5],
  ["field", "paper", 3],
  ["field", "sheet", 3],
];

describe("theme", () => {
  it("defines the same tokens for the light and the dark mode", () => {
    expect(palettes).toHaveLength(2);
    expect([...(palettes[1]?.keys() ?? [])]).toEqual([...(palettes[0]?.keys() ?? [])]);
  });

  it.each(PAIRS)("keeps %s readable on %s", (foreground, background, minimum) => {
    for (const palette of palettes) {
      const [a, b] = [palette.get(foreground), palette.get(background)];
      expect(a).toBeDefined();
      expect(b).toBeDefined();
      expect(contrast(a as string, b as string)).toBeGreaterThanOrEqual(minimum);
    }
  });
});

describe("Button", () => {
  it("does not submit a form unless asked to", () => {
    render(<Button variant="primary">x</Button>);
    expect(screen.getByRole("button").getAttribute("type")).toBe("button");
  });

  it("styles a link without turning it into a button", () => {
    render(
      <Button asChild>
        <a href="/documents">x</a>
      </Button>,
    );
    const link = screen.getByRole("link");
    expect(link.className).toContain("min-h-11");
    expect(link.hasAttribute("type")).toBe(false);
  });
});
