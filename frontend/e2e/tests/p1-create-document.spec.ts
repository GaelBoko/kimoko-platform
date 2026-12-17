// P1 (CLAUDE.md §1.4): the author creates a document, which appears "in construction".
import { expect, test } from "@playwright/test";

import { AUTHOR, createDocument, expectSound, personOf, uniqueTitle } from "./support";

test("P1: a new document appears in construction in « Mes documents »", async ({ browser }) => {
  const author = await personOf(browser, AUTHOR);
  const { page } = author;
  const title = uniqueTitle("Carnets de Mossaka");

  await createDocument(page, title);
  await expectSound(page);
  await page.getByRole("link", { name: "Mes documents", exact: true }).click();

  const entry = page.getByRole("listitem").filter({ hasText: title });
  await expect(entry).toContainText("En construction");
  await expectSound(page);
  // "My documents" does not repeat who the author is (F3): the list of all readable ones does.
  await page.getByLabel("Afficher").selectOption({ label: "Tous les lisibles" });
  await expect(entry).toContainText("Vous en êtes l'auteur");
  expect(author.errors).toEqual([]);
  await author.context.close();
});
