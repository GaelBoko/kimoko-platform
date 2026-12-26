// Renders a screen of the portal in jsdom, and reads it.
import axe from "axe-core";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect } from "vitest";

export function dom(element: ReactNode): Document {
  document.documentElement.lang = "fr";
  document.title = "x";
  document.body.innerHTML = renderToStaticMarkup(<main>{element}</main>);
  return document;
}
export const text = (node: ParentNode | null, selector: string) =>
  [...(node?.querySelectorAll(selector) ?? [])].map((found) => found.textContent?.trim());
export const href = (node: Document, label: string) =>
  [...node.querySelectorAll("a")].find((link) => link.textContent === label)?.getAttribute("href");

export async function expectAccessible(page: Document) {
  const { violations } = await axe.run(page, {
    rules: { "color-contrast": { enabled: false } }, // no layout in jsdom
  });
  expect(violations.map((violation) => violation.id)).toEqual([]);
}
