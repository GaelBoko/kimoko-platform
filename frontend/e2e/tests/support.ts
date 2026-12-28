// Signing in, and the checks every screen of a journey must pass. Fictitious data only.
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import {
  type Browser,
  type BrowserContextOptions,
  expect,
  type Page,
  test,
} from "@playwright/test";

export const AUTHOR = process.env.E2E_AUTHOR ?? "author@dev.local";
/** Another active member of the same organization. */
export const MEMBER = process.env.E2E_MEMBER ?? "guest@dev.local";
const PORTAL = process.env.E2E_PORTAL_URL ?? "https://portail.kimoko.localhost";
// Development accounts only (infra/compose/README.md).
const PASSWORD = process.env.E2E_PASSWORD ?? "kimoko-dev-password";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

/** Signs in from the current screen; the single sign-on session may skip the form. */
export async function signIn(page: Page, email: string, button = "Se connecter") {
  await page.getByRole("button", { name: button }).click();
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

/** A browser session of its own, and the errors its pages raise. */
async function sessionOf(browser: Browser, options: BrowserContextOptions = {}) {
  const { baseURL, ignoreHTTPSErrors, locale, serviceWorkers, viewport } = test.info().project.use;
  const context = await browser.newContext({
    ...(baseURL !== undefined && { baseURL }),
    ...(ignoreHTTPSErrors !== undefined && { ignoreHTTPSErrors }),
    ...(locale !== undefined && { locale }),
    ...(serviceWorkers !== undefined && { serviceWorkers }),
    ...(viewport !== undefined && { viewport }),
    ...options,
  });
  const page = await context.newPage();
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    if (response.status() >= 500) errors.push(`${response.status()} ${response.url()}`);
  });
  return { context, page, errors };
}

/** A person signed in to the application. */
export async function personOf(browser: Browser, email: string) {
  const session = await sessionOf(browser);
  await session.page.goto("/");
  await signIn(session.page, email);
  return session;
}

/** Someone on the public portal, without an account. */
export const visitorOf = (browser: Browser, options: BrowserContextOptions = {}) =>
  sessionOf(browser, { baseURL: PORTAL, ...options });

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

/**
 * Calls the private API with the session of the application open in `page`, for what no screen
 * offers. It must be created before the calls of the application it takes the session from. The
 * browser sends the request: the test process would ignore `E2E_HOST_RULES`.
 */
export function apiOf(page: Page) {
  let session: Record<string, string> = {};
  page.on("request", (request) => {
    const { authorization, "x-organization-id": organization } = request.headers();
    if (new URL(request.url()).pathname.startsWith("/api/v1/") && authorization && organization) {
      session = { Authorization: authorization, "X-Organization-Id": organization };
    }
  });
  return async (path: string, body?: object): Promise<unknown> => {
    const answer = await page.evaluate(
      async ({ path, init }) => {
        const response = await fetch(path, init);
        return { ok: response.ok, status: response.status, text: await response.text() };
      },
      {
        path,
        init: {
          method: body === undefined ? "GET" : "POST",
          headers: {
            ...session,
            ...(body !== undefined && {
              "Content-Type": "application/json",
              "Idempotency-Key": randomUUID(),
            }),
          },
          ...(body !== undefined && { body: JSON.stringify(body) }),
        },
      },
    );
    expect(answer.ok, `${path}: ${answer.status}`).toBe(true);
    return JSON.parse(answer.text);
  };
}

export async function createDocument(page: Page, title: string) {
  await page.getByRole("link", { name: "Mes documents", exact: true }).click();
  await page.getByRole("button", { name: "Nouveau document" }).click();
  const form = page.getByRole("form", { name: "Nouveau document" });
  await form.getByLabel("Titre", { exact: true }).fill(title);
  await form.getByRole("button", { name: "Créer le document" }).click();
  // The new document opens.
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
}

/** Adds a page to the document on screen and opens it; `date`: a year, for the chronology. */
export async function openNewPage(
  page: Page,
  title: string,
  sheet: { author: string; year?: string },
) {
  await page.getByLabel("Titre de la nouvelle page").fill(title);
  await page.getByRole("button", { name: "Ajouter la page" }).click();
  await page.getByRole("link", { name: `Modifier « ${title} »` }).click();
  const author = page.getByLabel("Auteur", { exact: true });
  await expect(page.getByRole("button", { name: /^Fiche de la page/ })).toBeVisible();
  if (!(await author.isVisible())) {
    await page.getByRole("button", { name: /^Fiche de la page/ }).click();
  }
  await author.fill(sheet.author);
  if (sheet.year !== undefined) {
    await page.getByLabel("Précision de la date").selectOption({ label: "Année" });
    await page.getByLabel("Début", { exact: true }).fill(sheet.year);
  }
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect(page.getByText("Modifications enregistrées.")).toBeVisible();
}

export async function addText(page: Page, text: string) {
  await page.getByLabel("Nouveau bloc de texte").fill(text);
  await page.getByRole("button", { name: "Ajouter le bloc" }).click();
  await expect(page.getByText(text)).toBeVisible();
}

/** Archives the page on screen, which holds a block without a source, then goes back to the
 * document. Gives the id of the page and its citation. */
export async function archivePage(page: Page, number: number) {
  const id = new URL(page.url()).pathname.split("/").pop() ?? "";
  expect(id).toMatch(/^[0-9a-f-]{36}$/);
  await page.getByRole("button", { name: "Archiver…" }).click();
  const dialog = page.getByRole("alertdialog");
  // The preview is made again once this is accepted: the box leaves before it reads as checked.
  await dialog.getByLabel(/^Archiver quand même/).click({ timeout: 60_000 });
  await dialog.getByLabel(/relu l.aperçu/).check({ timeout: 60_000 });
  await dialog.getByRole("button", { name: "Archiver définitivement" }).click();
  await expect(dialog.getByText(`Page ${number} archivée`)).toBeVisible({ timeout: 60_000 });
  const citation = await dialog.locator("code").last().innerText();
  await dialog.getByRole("button", { name: /^Retour à l.atelier/ }).click();
  await expect(dialog).toBeHidden();
  return { id, citation };
}

/** Titles are unique: a journey leaves its documents behind. */
export const uniqueTitle = (name: string) =>
  `${name} (fictif) ${test.info().project.name} ${Date.now().toString(36)}`;
