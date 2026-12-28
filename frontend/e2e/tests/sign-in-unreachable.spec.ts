// The identity service does not answer (E14.1b): the application says so instead of leaving for
// the browser's error page, then comes back to the screen that was asked for.
import { expect, test } from "@playwright/test";

import { AUTHOR, expectSound, signIn } from "./support";

test("stays in the application until the identity service answers", async ({ page }) => {
  await page.goto("/documents");
  const origin = new URL(page.url()).origin;
  const identity = (url: URL) => url.hostname.startsWith("auth.");
  await page.route(identity, (route) => route.abort());

  await page.getByRole("button", { name: "Se connecter" }).click();
  const title = page.getByRole("heading", { name: "Connexion impossible pour l'instant" });
  await expect(title).toBeFocused();
  expect(new URL(page.url()).origin).toBe(origin);
  await expectSound(page);

  await page.getByRole("button", { name: "Réessayer" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "Le service de connexion ne répond toujours pas.",
  );
  await expectSound(page);

  await page.unroute(identity);
  await signIn(page, AUTHOR, "Réessayer");
  await expect(page).toHaveURL(/\/documents$/);
});
