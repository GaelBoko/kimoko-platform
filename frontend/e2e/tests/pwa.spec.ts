// The installable application (E14.1): the service worker stores the application, never an answer
// of the private API (SECURITY_MODEL.md §16).
import { expect, test } from "@playwright/test";

import { AUTHOR, createDocument, expectSound, personOf, signIn, uniqueTitle } from "./support";

test("the cache holds the application only, which opens offline", async ({ browser }) => {
  const { context, page, errors } = await personOf(browser, AUTHOR);
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => undefined));
  // The worker controls the pages loaded after its installation; the session is in memory only.
  await page.reload();
  await signIn(page, AUTHOR);
  expect(await page.evaluate(() => navigator.serviceWorker.controller !== null)).toBe(true);
  await createDocument(page, uniqueTitle("Carnet hors connexion"));

  const stored = await page.evaluate(async () => {
    const names = await caches.keys();
    const requests = await Promise.all(names.map(async (name) => (await caches.open(name)).keys()));
    return requests.flat().map((request) => request.url);
  });
  const origin = new URL(page.url()).origin;
  expect(stored.length).toBeGreaterThan(0);
  expect(stored.filter((url) => new URL(url).origin !== origin)).toEqual([]);
  expect(stored.filter((url) => new URL(url).pathname.startsWith("/api"))).toEqual([]);
  // Nothing of the return from the sign-in, whose address holds a code.
  expect(stored.filter((url) => /[?&](code|state)=/.test(url))).toEqual([]);
  expect(errors).toEqual([]);

  // An address of the API opened in the browser is answered by the API, not by the application.
  const health = await page.goto("/api/v1/health");
  expect(health?.fromServiceWorker()).toBe(false);
  expect(await health?.text()).not.toContain('id="root"');

  await page.goto("/documents");
  await context.setOffline(true);
  const script = page.waitForResponse((response) => /\/assets\/index-.*\.js$/.test(response.url()));
  const document = await page.reload();
  expect(document?.fromServiceWorker()).toBe(true);
  expect((await script).fromServiceWorker()).toBe(true);
  await expect(page.getByRole("heading", { name: "Pas de réseau" })).toBeVisible();
  await expectSound(page);
  await page.getByRole("button", { name: "Réessayer" }).click();
  await expect(page.getByRole("alert")).toHaveText("Toujours pas de réseau.");

  await context.setOffline(false);
  await expect(page.getByRole("status")).toHaveText("Le réseau est revenu.");
  await signIn(page, AUTHOR);
  await expect(page).toHaveURL(/\/documents$/);
  expect(errors).toEqual([]);
  await context.close();
});
