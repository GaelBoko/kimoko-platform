// Signing in, and the checks every screen of a journey must pass. Fictitious data only.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import { type Browser, expect, type Page, test } from "@playwright/test";

export const AUTHOR = process.env.E2E_AUTHOR ?? "author@dev.local";
/** Another active member of the same organization. */
export const MEMBER = process.env.E2E_MEMBER ?? "guest@dev.local";
// Development accounts only (infra/compose/README.md).
const PASSWORD = process.env.E2E_PASSWORD ?? "kimoko-dev-password";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

/** Signs in from the current screen; the single sign-on session may skip the form. */
export async function signIn(page: Page, email: string) {
  await page.getByRole("button", { name: "Se connecter" }).click();
  const form = page.locator("#username");
  const signedIn = page.getByRole("button", { name: "Se déconnecter" });
  await expect(form.or(signedIn)).toBeVisible();
  if (await form.isVisible()) {
    await form.fill(email);
    await page.locator("#password").fill(PASSWORD);
    await page.locator("#kc-login").click();
  }
  await expect(signedIn).toBeVisible({ timeout: 30_000 });
}

/** A person with their own browser session, and the errors their pages raise. */
export async function personOf(browser: Browser, email: string) {
  const { baseURL, ignoreHTTPSErrors, locale, viewport } = test.info().project.use;
  const context = await browser.newContext({
    ...(baseURL !== undefined && { baseURL }),
    ...(ignoreHTTPSErrors !== undefined && { ignoreHTTPSErrors }),
    ...(locale !== undefined && { locale }),
    ...(viewport !== undefined && { viewport }),
  });
  const page = await context.newPage();
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    if (response.status() >= 500) errors.push(`${response.status()} ${response.url()}`);
  });
  await page.goto("/");
  await signIn(page, email);
  return { context, page, errors };
}

/** No horizontal overflow, and no axe violation, contrast included. */
export async function expectSound(page: Page) {
  await page.addScriptTag({ content: AXE });
  const found = await page.evaluate(async () => {
    const { axe } = window as unknown as {
      axe: { run: (root: Document) => Promise<{ violations: { id: string }[] }> };
    };
    const { violations } = await axe.run(document);
    const root = document.documentElement;
    return {
      overflow: root.scrollWidth - root.clientWidth,
      violations: violations.map((violation) => violation.id),
    };
  });
  expect(found).toEqual({ overflow: 0, violations: [] });
}

export async function createDocument(page: Page, title: string) {
  await page.getByRole("link", { name: "Mes documents", exact: true }).click();
  await page.getByRole("button", { name: "Nouveau document" }).click();
  const form = page.getByRole("form", { name: "Créer un document" });
  await form.getByLabel("Titre", { exact: true }).fill(title);
  await form.getByRole("button", { name: "Créer le document" }).click();
  // The new document opens.
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
}

/** Titles are unique: a journey leaves its documents behind. */
export const uniqueTitle = (name: string) =>
  `${name} (fictif) ${test.info().project.name} ${Date.now().toString(36)}`;
