// P10 (E9.3): search a word, open the result at the passage found. Drafts of another author never
// appear (INV-4, H-21). Archived pages need the whole ingestion chain (OCR): that path is covered
// by the Vitest screen tests and the back-end tests; this journey uses the author's own drafts.
import { randomUUID } from "node:crypto";

import { expect, test } from "@playwright/test";

import { AUTHOR, createDocument, expectSound, MEMBER, personOf, uniqueTitle } from "./support";

test("P10: search a word, open the page at the passage, another member sees nothing", async ({
  browser,
}) => {
  const author = await personOf(browser, AUTHOR);
  const { page } = author;
  const title = uniqueTitle("Recherche");
  // Nothing like the word of another run: drafts are searched by likeness (pg_trgm).
  const word = `c${randomUUID().replaceAll("-", "").slice(0, 15)}`;

  await test.step("a draft that holds a unique word", async () => {
    await createDocument(page, title);
    await page.getByLabel("Titre de la nouvelle page").fill("Le marché");
    await page.getByRole("button", { name: "Ajouter la page" }).click();
    await page.getByRole("link", { name: "Modifier « Le marché »" }).click();
    await page
      .getByLabel("Nouveau bloc de texte")
      .fill(`Les pirogues ${word} accostaient (fictif).`);
    await page.getByRole("button", { name: "Ajouter le bloc" }).click();
    await expect(page.getByText(word)).toBeVisible();
  });

  await test.step("search it, open it at the passage", async () => {
    await page.getByRole("link", { name: "Recherche", exact: true }).click();
    await page.getByLabel("Pages").selectOption({ label: "Mes brouillons" });
    await page.getByLabel("Mot ou expression").fill(word);
    await page.getByRole("button", { name: "Rechercher", exact: true }).click();
    const hit = page.getByRole("link", { name: `${title} · Brouillon` });
    await expect(hit).toBeVisible();
    await expect(page.getByRole("status").filter({ hasText: "Environ 1 résultat" })).toBeVisible();
    await expectSound(page);
    await hit.click();
    const mark = page.locator("mark", { hasText: word });
    await expect(mark).toBeVisible();
    await expectSound(page);
  });

  await test.step("another member does not find the draft", async () => {
    const other = await personOf(browser, MEMBER);
    await other.page.getByRole("link", { name: "Recherche", exact: true }).click();
    await other.page.getByLabel("Pages").selectOption({ label: "Archivées et brouillons" });
    await other.page.getByLabel("Mot ou expression").fill(word);
    await other.page.getByRole("button", { name: "Rechercher", exact: true }).click();
    await expect(other.page.getByText(/Aucune page ne correspond/)).toBeVisible();
    await expect(other.page.getByText(word)).toBeHidden();
  });
});
