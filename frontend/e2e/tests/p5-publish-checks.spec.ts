// P5 (E10.5b): authorize a publication, read the checks, settle what fails, run them again. The
// page shows an identifiable person whose consent covers the archive only: archiving passes, the
// publication check `consent.required` fails until a consent to publish is recorded. The consent
// is recorded through the API, as the editor of an archived page may not offer it. Fictitious data.
import { expect, type Page, test } from "@playwright/test";

import {
  addText,
  apiOf,
  archivePage,
  AUTHOR,
  createDocument,
  expectSound,
  openNewPage,
  personOf,
  uniqueTitle,
} from "./support";

/** The checks run in the worker: a campaign may take a while on a development stack. */
const CHECKS = { timeout: 120_000 };

/** The result of a rule, in the table (wide screens) or its card (narrow screens). */
const result = (page: Page, rule: string) =>
  page
    .getByRole("row", { name: new RegExp(`^${rule}`) })
    .or(
      page
        .getByRole("listitem")
        .filter({ has: page.getByRole("heading", { level: 3, name: rule, exact: true }) }),
    );

test("P5: authorize, a check fails, the consent recorded, the checks run again", async ({
  browser,
}) => {
  const author = await personOf(browser, AUTHOR);
  const { page } = author;
  const title = uniqueTitle("Publication");
  const api = apiOf(page);

  const pageId = await test.step("an archived page about an identifiable person", async () => {
    await createDocument(page, title);
    await openNewPage(page, "La vendeuse", { author: "Enquêtrice fictive" });
    await addText(page, "Une vendeuse du marché, reconnaissable sur la photo (fictif).");
    await page.getByRole("button", { name: /^Sensibilité et consentements du bloc 1/ }).click();
    const sensitivity = page.getByRole("form", { name: "Sensibilité du bloc 1" });
    await sensitivity.getByLabel("Sensibilité").selectOption({ label: "Personne identifiable" });
    await sensitivity.getByRole("button", { name: "Enregistrer la sensibilité" }).click();
    await expect(page.getByText("Sensibilité enregistrée.")).toBeVisible();

    // Enough to archive (R5), not to publish: the scope is the archive only.
    await page.getByRole("button", { name: "Enregistrer un consentement" }).click();
    const consent = page.getByRole("form", { name: "Enregistrer un consentement sur le bloc 1" });
    await consent.getByLabel("Nom (protégé, visible de vous seul)").fill("Personne fictive");
    await consent.getByLabel("Portée").selectOption({ label: "Archivage seulement" });
    await consent.getByRole("button", { name: "Enregistrer le consentement" }).click();
    await expect(page.getByText("Consentement enregistré.")).toBeVisible();

    return (await archivePage(page, 1)).id;
  });

  await test.step("ask for the publication and authorize it on screen", async () => {
    await page.getByRole("link", { name: "Préparer une publication" }).click();
    await page.getByLabel(/^Titre public/).fill(title);
    await page.getByLabel(/^Licence/).selectOption("CC-BY-4.0");
    await page.getByLabel("J'ai lu la déclaration et je l'accepte.").check();
    await page.getByRole("button", { name: "Autoriser la publication" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Autoriser" }).click();
    await expect(page.getByRole("heading", { level: 2, name: "Contrôles" })).toBeVisible();
  });

  await test.step("the consent check fails", async () => {
    await expect(result(page, "Consentements")).toContainText("Échec", CHECKS);
    await expect(page.getByText("À corriger", { exact: true })).toBeVisible();
    await expect(
      result(page, "Consentements").getByRole("link", {
        name: "Gérer les consentements de la page 1",
      }),
    ).toBeVisible();
    await expectSound(page);
  });

  await test.step("a consent to publish recorded for the page", async () => {
    await api("/api/v1/consents", {
      page_id: pageId,
      subject_kind: "person",
      subject_label: "Personne fictive",
      consent_type: "image_rights",
      scope: "archive_and_publish",
    });
  });

  await test.step("the checks run again, nothing blocking fails any more", async () => {
    await page.getByRole("button", { name: "Relancer les contrôles" }).click();
    await expect(page.getByText("Contrôles relancés.")).toBeVisible();
    // Ready, or already published by the platform: no blocking rule stops it any more.
    await expect(
      page
        .getByText("Plus aucune règle bloquante n'empêche la publication.")
        .or(page.getByText("Publiée", { exact: true })),
    ).toBeVisible(CHECKS);
    await expect(page.getByText(/points? à corriger avant la publication/)).toBeHidden();
    await expectSound(page);
  });

  expect(author.errors).toEqual([]);
  await author.context.close();
});
