// P2 and the demonstration of E4 (ROADMAP.md): three pages in construction with text, image and
// source, a reorder, a guest contributor, and drafts unseen by another member.
import { expect, type Page, test } from "@playwright/test";

import {
  AUTHOR,
  createDocument,
  expectSound,
  MEMBER,
  personOf,
  signIn,
  uniqueTitle,
} from "./support";

// A stack without object storage cannot receive files: the step is then reported as skipped.
const NO_STORAGE = process.env.E2E_NO_STORAGE === "1";
const PIXEL = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64",
);
const TITLES = ["Le marché", "Les pêcheurs", "La veillée"];

/** Searches « Mes documents » among everything the person may read. */
async function searchDocuments(page: Page, title: string) {
  await page.getByRole("link", { name: "Mes documents", exact: true }).click();
  await page.getByLabel("Afficher").selectOption({ label: "Tous ceux que je peux lire" });
  await page.getByLabel("Chercher dans les titres").fill(title);
  await page.getByRole("button", { name: "Chercher", exact: true }).click();
}

/** Titles of the pages in construction, in order, as the "Atelier" shows them. */
const drafts = (page: Page) => page.getByRole("link", { name: /^Modifier « / });

test("P2: compose pages, invite a contributor, keep drafts private", async ({ browser }) => {
  const author = await personOf(browser, AUTHOR);
  const { page } = author;
  const title = uniqueTitle("Le fleuve");

  await test.step("three pages, the last one moved up", async () => {
    await createDocument(page, title);
    for (const [index, name] of TITLES.entries()) {
      await page.getByLabel("Titre de la nouvelle page").fill(name);
      await page.getByRole("button", { name: "Ajouter la page" }).click();
      await expect(drafts(page)).toHaveCount(index + 1);
    }
    await page.getByRole("button", { name: "Monter « La veillée »" }).click();
    await expect(drafts(page).nth(1)).toHaveAccessibleName("Modifier « La veillée »");
    await expectSound(page);
  });

  await test.step("a text block, « Non sourcé » until a source is cited", async () => {
    await page.getByRole("link", { name: "Modifier « Le marché »" }).click();
    await page.getByLabel("Nouveau bloc de texte").fill("Les pirogues accostaient (fictif).");
    await page.getByRole("button", { name: "Ajouter le bloc" }).click();
    await expect(page.getByText("Non sourcé")).toBeVisible();
    await page.getByRole("button", { name: "Ajouter une source au bloc 1" }).click();
    await page.getByLabel("Type de source").selectOption({ label: "Source orale" });
    await page.getByLabel("Référence", { exact: true }).fill(`Entretien fictif ${title}`);
    await expectSound(page);
    await page.getByRole("button", { name: "Citer cette source" }).click();
    await expect(page.getByRole("list", { name: "Sources du bloc 1" })).toContainText(title);
    await expect(page.getByText("Non sourcé")).toBeHidden();
    await expectSound(page);
  });

  await test.step("an image block", async () => {
    if (NO_STORAGE) {
      test.info().annotations.push({ type: "skipped step", description: "image: no storage" });
      return;
    }
    await page.getByLabel("Fichier", { exact: true }).setInputFiles({
      name: "debarcadere.png",
      mimeType: "image/png",
      buffer: PIXEL,
    });
    await page.getByRole("button", { name: "Ajouter à la page" }).click();
    await expect(page.getByRole("heading", { name: "Bloc 2 · Image" })).toBeVisible({
      timeout: 60_000,
    });
  });

  const member = await personOf(browser, MEMBER);
  // A document with drafts only does not exist for the others (R1, H-21).
  const NOTHING = "Aucun document ne correspond à ces filtres. Modifiez la recherche ou l'état.";
  const searchAgain = async () => {
    await member.page.goto("/");
    await signIn(member.page, MEMBER);
    await searchDocuments(member.page, title);
  };

  await test.step("another member does not see the document in construction", async () => {
    await searchDocuments(member.page, title);
    await expect(member.page.getByText(NOTHING)).toBeVisible();
  });

  const name = await test.step("invited, they see the drafts", async () => {
    await page.getByRole("link", { name: "Retour à l'atelier" }).click();
    await page.getByLabel("Adresse d'un membre de l'organisation").fill(MEMBER);
    await page.getByRole("button", { name: "Inviter", exact: true }).click();
    await expect(page.getByText("Invitation enregistrée.")).toBeVisible();
    const guests = page.getByRole("list", { name: "Contributeurs invités" });
    const remove = guests.getByRole("button", { name: /^Retirer / });
    await expect(remove).toBeVisible();
    await expectSound(page);
    await searchAgain();
    await member.page.getByRole("link", { name: title }).click();
    await expect(drafts(member.page)).toHaveCount(TITLES.length);
    await expect(member.page.getByRole("heading", { name: "Contributeurs invités" })).toBeHidden();
    return remove;
  });

  await test.step("removed, they do not any more", async () => {
    page.once("dialog", (dialog) => void dialog.accept());
    await name.click();
    await expect(page.getByText("Personne n'est invité sur ce document.")).toBeVisible();
    await searchAgain();
    await expect(member.page.getByText(NOTHING)).toBeVisible();
  });

  expect(author.errors).toEqual([]);
  expect(member.errors).toEqual([]);
  await member.context.close();
  await author.context.close();
});
