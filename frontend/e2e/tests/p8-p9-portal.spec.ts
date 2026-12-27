// P8 and P9 (E11.6d): publish a document from the application with blocks left out, then read it,
// cite it and search it on the portal, as a visitor without an account. A word that only the left
// out blocks hold must not come out anywhere (INV-3, INV-9). The checks, the recognition of the
// text and the public copy are made by the workers of the stack (README.md). Fictitious data.
import { type Browser, expect, type Page, test } from "@playwright/test";
import { getDocument, OPS } from "pdfjs-dist/legacy/build/pdf.mjs";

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
  visitorOf,
} from "./support";

/** The workers read the images, run the checks and make the public copy. */
const WORKERS = { timeout: 180_000 };
/** Drawn in the image left out. A plain word: the recognition must read it for certain. */
const DRAWN = "HIPPOPOTAME";

interface Published {
  title: string;
  /** Published, on page 1 and nowhere else. */
  place: string;
  /** In the text block left out of page 1. */
  excluded: string;
  /** In a page still in construction. */
  drafted: string;
  /** Citation of page 1, as the application gives it. */
  citation: string;
  /** `<org>/<slug>`, read from the address of the portal. */
  reference: string;
}
let published: Published;

/** An image of a few words, made by the browser: nothing to keep in the repository. */
async function drawing(browser: Browser, words: string) {
  const page = await browser.newPage({ viewport: { width: 1200, height: 400 } });
  await page.setContent(`<p style="margin:120px 80px;font:80px Arial,sans-serif">${words}</p>`);
  const buffer = await page.screenshot();
  await page.close();
  return buffer;
}

async function addImage(page: Page, position: number, name: string, buffer: Buffer) {
  await page
    .getByLabel("Fichier", { exact: true })
    .setInputFiles({ name, mimeType: "image/png", buffer });
  await page.getByRole("button", { name: "Ajouter à la page" }).click();
  await expect(page.getByRole("heading", { name: `Bloc ${position} · Image` })).toBeVisible({
    timeout: 60_000,
  });
}

/** The text of a page is made after its archiving, typed text included. A publication takes the text
 * that exists when it is made: asked too early, it could not be found by a search. */
async function expectTextRead(api: ReturnType<typeof apiOf>, id: string, words: string[]) {
  await expect
    .poll(
      async () => {
        const text = JSON.stringify(await api(`/api/v1/pages/${id}/text`)).toLowerCase();
        return words.filter((word) => !text.includes(word.toLowerCase()));
      },
      { ...WORKERS, intervals: [2_000] },
    )
    .toEqual([]);
}

test.beforeAll("publish a document with blocks left out", async ({ browser }) => {
  test.setTimeout(480_000);
  const stamp = Date.now().toString(36);
  const title = uniqueTitle("Carnet du marché");
  const place = `mbongi${stamp}`;
  const excluded = `canari${stamp}`;
  const drafted = `ebauche${stamp}`;
  const sheet = { author: "Enquêtrice fictive" };

  const author = await personOf(browser, AUTHOR);
  const { page } = author;
  const api = apiOf(page);
  await createDocument(page, title);

  await openNewPage(page, "Le débarcadère", { ...sheet, year: "1962" });
  await addText(page, `Au marché de ${place}, les marchés ouvrent à l'aube (fictif).`);
  await page.getByRole("button", { name: "Ajouter une source au bloc 1" }).click();
  await page.getByLabel("Type de source").selectOption({ label: "Source orale" });
  await page.getByLabel("Référence", { exact: true }).fill(`Entretien fictif ${stamp}`);
  await page.getByRole("button", { name: "Citer cette source" }).click();
  await expect(page.getByRole("list", { name: "Sources du bloc 1" })).toContainText(stamp);
  await addText(page, `Note à ne pas publier : ${excluded} (fictif).`);
  await addImage(page, 3, "marche.png", await drawing(browser, "Le marché du village"));
  await addImage(page, 4, "exclue.png", await drawing(browser, `Note ${DRAWN}`));
  const first = await archivePage(page, 1);

  await openNewPage(page, "La veillée", { ...sheet, year: "1958" });
  await addText(page, "Les anciens racontaient le fleuve (fictif).");
  const second = await archivePage(page, 2);

  await openNewPage(page, "Page inachevée", sheet);
  await addText(page, `Encore à relire : ${drafted} (fictif).`);
  await page.getByRole("link", { name: "Retour à l'atelier" }).click();

  // Proof that the canaries are alive: the private side knows them.
  await expectTextRead(api, first.id, [place, excluded, DRAWN, "village"]);
  await expectTextRead(api, second.id, ["fleuve"]);

  await page.getByRole("link", { name: "Préparer une publication" }).click();
  await page.getByLabel("Une sélection").check();
  const tree = page.getByRole("list", { name: "Pages archivées" });
  await expect(tree.getByRole("group")).toHaveCount(2); // never the page in construction (INV-3)
  await tree
    .getByRole("group", { name: "Page 1 : Le débarcadère" })
    .getByRole("button", { name: "Blocs" })
    .click();
  await tree.getByRole("checkbox", { name: /^Bloc 2 · Texte/ }).uncheck();
  await tree.getByRole("checkbox", { name: /^Bloc 4 · Image/ }).uncheck();
  await page.getByLabel(/^Titre public/).fill(title);
  await page.getByLabel(/^Licence/).selectOption("CC-BY-4.0");
  await page.getByLabel("Téléchargement").selectOption({ label: "Téléchargement autorisé" });
  await page.getByLabel("J'ai lu la déclaration et je l'accepte.").check();
  await expectSound(page);
  await page.getByRole("button", { name: "Autoriser la publication" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Autoriser" }).click();
  await expect(page.getByText("Publiée", { exact: true })).toBeVisible(WORKERS);
  expect(author.errors).toEqual([]);
  await author.context.close();

  published = { title, place, excluded, drafted, citation: first.citation, reference: "" };
  const visitor = await visitorOf(browser);
  await visitor.page.goto("/");
  await visitor.page.getByRole("link", { name: title, exact: true }).click();
  await expect(visitor.page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  published.reference = new URL(visitor.page.url()).pathname.replace(/^\/p\//, "");
  expect(published.reference).toMatch(/^[a-z0-9-]+\/[a-z0-9-]+$/);
  await visitor.context.close();
});

/** Titles of the pages listed, in order. */
const listed = (page: Page) => page.locator("main ol").getByRole("heading", { level: 3 });

/** A block of the page on screen, by a word of its content. */
const block = (page: Page, content: string) =>
  page.locator("article section").filter({ hasText: content });

test("P8: read a publication in both orders, its marks of trust, cite a page", async ({
  browser,
}) => {
  const { title, place, citation, reference } = published;
  const visitor = await visitorOf(browser);
  const { page } = visitor;

  await test.step("the publication, by number then in chronological order", async () => {
    await page.goto(`/p/${reference}`);
    await expect(page.getByText("2 pages publiées")).toBeVisible();
    await expect(listed(page)).toHaveText(["Le débarcadère", "La veillée"]);
    await expectSound(page);
    await page.getByRole("link", { name: "Chronologie" }).click();
    await expect(listed(page)).toHaveText(["La veillée", "Le débarcadère"]);
    await expectSound(page);
  });

  await test.step("a page published in part, with a source", async () => {
    await page.getByRole("link", { name: "Le débarcadère" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Le débarcadère" })).toBeVisible();
    await expect(page.getByText("Une partie seulement de cette page est publiée.")).toBeVisible();
    await expect(page.getByText("Date : 1962")).toBeVisible();
    await expect(page.locator("article section")).toHaveCount(2);
    await expect(block(page, place)).toContainText("Source enregistrée, détail non disponible");
    await expect(block(page, place).getByText("Non sourcé")).toHaveCount(0);
    // The image is served, not only announced.
    const image = page.getByRole("img", { name: /^Image du document/ });
    await expect
      .poll(() => image.evaluate((node: HTMLImageElement) => node.naturalWidth))
      .toBeGreaterThan(0);
    await expectSound(page);
  });

  await test.step("cite it, as in the application (H-18)", async () => {
    await expect(page.getByText(citation, { exact: true })).toBeVisible();
    await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
    await page.getByRole("button", { name: "Copier la citation" }).click();
    await expect(page.getByText("Citation copiée.")).toBeVisible();
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    expect(copied).toBe(`${citation}. ${new URL(`/p/${reference}/1`, page.url()).href}`);
    expect(copied).toContain(title);
  });

  await test.step("the next page has no source, and says so (INV-8)", async () => {
    await page.getByRole("link", { name: /^Page suivante/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: "La veillée" })).toBeVisible();
    await expect(block(page, "fleuve").getByText("Non sourcé")).toBeVisible();
    await expectSound(page);
  });

  expect(visitor.errors).toEqual([]);
  await visitor.context.close();
});

test("P9: search a word, open the page at the passage found", async ({ browser }) => {
  const { title, place, excluded, drafted, reference } = published;
  const visitor = await visitorOf(browser);
  const { page } = visitor;
  const search = async (words: string) => {
    await page.getByLabel("Chercher dans les pages publiées").fill(words);
    await page.getByRole("button", { name: "Rechercher", exact: true }).click();
  };

  await test.step("search from the home page", async () => {
    await page.goto("/");
    await expectSound(page);
    await search(`marché ${place}`);
    await expect(page.getByRole("heading", { name: "Environ 1 page" })).toBeVisible();
    const hit = page.locator("main ol > li");
    await expect(hit).toHaveCount(1);
    await expect(hit).toContainText(title);
    await expect(hit.locator("mark", { hasText: place })).toBeVisible();
    await expectSound(page);
    await hit.getByRole("link", { name: "Le débarcadère" }).click();
  });

  await test.step("the words are highlighted, in the text and in the image", async () => {
    await expect(
      page.getByText(`Passages surlignés pour « marché ${place} » : 4`, { exact: true }),
    ).toBeVisible();
    await expect(page.locator("article mark")).toHaveText(["marché", place, "marchés"]);
    await expect(page.locator("article figure rect")).toHaveCount(1);
    await expectSound(page);
    await page.getByRole("link", { name: "Aller au premier" }).click();
    await expect(page).toHaveURL(/#passage$/);
    await expect(page.locator("#passage")).toHaveText("marché");
    await expect(page.locator("#passage")).toBeInViewport();
  });

  await test.step("take the highlighting off", async () => {
    await page.getByRole("link", { name: "Retirer le surlignage" }).click();
    await expect(page).toHaveURL(new RegExp(`/p/${reference}/1$`));
    await expect(page.locator("article mark, article figure rect")).toHaveCount(0);
    await expect(page.getByText(/^Passages surlignés/)).toHaveCount(0);
  });

  await test.step("what is not published is not found", async () => {
    await page.goto("/recherche");
    for (const word of [excluded, drafted, `${DRAWN} ${place}`]) {
      await search(word);
      await expect(page.getByRole("heading", { name: "Aucune page trouvée" })).toBeVisible();
      await expect(page.locator("main ol > li")).toHaveCount(0);
    }
    await expectSound(page);
  });

  expect(visitor.errors).toEqual([]);
  await visitor.context.close();
});

test("P8 and P9 without JavaScript", async ({ browser }) => {
  const { place, reference } = published;
  const visitor = await visitorOf(browser, { javaScriptEnabled: false });
  const { page } = visitor;
  await page.goto(`/p/${reference}`);
  await page.getByRole("link", { name: "Chronologie" }).click();
  await expect(listed(page)).toHaveText(["La veillée", "Le débarcadère"]);

  await page.goto("/");
  await page.getByLabel("Chercher dans les pages publiées").fill(place);
  await page.getByRole("button", { name: "Rechercher", exact: true }).click();
  await page.getByRole("link", { name: "Le débarcadère" }).click();
  await expect(page.locator("article mark")).toHaveText([place]);
  await page.getByRole("link", { name: "Retirer le surlignage" }).click();
  await expect(page.locator("article mark")).toHaveCount(0);
  await expect(page.getByText(`${reference}/p/1`, { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Copier la citation" })).toBeHidden();
  await visitor.context.close();
});

test("canary: what was left out is nowhere in the public zone", async ({ browser }) => {
  const { place, excluded, drafted, reference } = published;
  const visitor = await visitorOf(browser);
  const { page } = visitor;
  await page.goto(`/p/${reference}/1`);
  const secrets = [excluded, drafted, DRAWN.toLowerCase()];
  const expectNoSecret = (where: string, content: string) => {
    const text = content.toLowerCase();
    expect(
      secrets.filter((secret) => text.includes(secret)),
      where,
    ).toEqual([]);
  };

  const api = `/public/v1/publications/${reference}`;
  const cite = `/public/v1/cite/${reference}/1`;
  // Each address with a word it must hold: an empty or wrong answer would prove nothing.
  const oai = encodeURIComponent(`oai:${new URL(page.url()).hostname}:${reference}`);
  const answers: [address: string, holds: string][] = [
    [`/p/${reference}`, "débarcadère"],
    [`/p/${reference}?order=chronology`, "débarcadère"],
    [`/p/${reference}/1`, place],
    [`/p/${reference}/1?q=${encodeURIComponent(`marché ${place}`)}`, place],
    [`/p/${reference}/2`, "fleuve"],
    [`/recherche?q=${place}`, place],
    [api, reference.split("/")[1] ?? ""],
    [`${api}/pages`, "débarcadère"],
    [`${api}/pages/1`, place],
    [`${api}/pages/2`, "fleuve"],
    [`${api}/pages/1/positions`, "village"],
    [`/public/v1/search?q=${place}`, place],
    [cite, reference],
    [`${cite}?format=ris`, reference],
    [`${cite}?format=bibtex`, reference],
    [`${cite}?format=csl-json`, reference],
    [`/oai?verb=GetRecord&metadataPrefix=oai_dc&identifier=${oai}`, reference],
  ];
  for (const [address, holds] of answers) {
    await test.step(address.split("?")[0] ?? address, async () => {
      const { status, text } = await page.evaluate(async (url) => {
        const response = await fetch(url);
        return { status: response.status, text: await response.text() };
      }, address);
      expect(status, address).toBe(200);
      expect(text.toLowerCase(), address).toContain(holds.toLowerCase());
      expectNoSecret(address, text);
    });
  }

  await test.step("the PDF copy: its text, its images and its metadata", async () => {
    const redirected = page.waitForResponse((response) =>
      response.url().endsWith("/files/public_copy"),
    );
    await page.getByRole("link", { name: "Télécharger en PDF" }).click();
    const location = (await (await redirected).headerValue("location")) ?? "";
    // Read from the origin of the files, which allows no other one; its root answers 403.
    const files = await visitor.context.newPage();
    await files.goto(new URL("/", location).href);
    const bytes = await files.evaluate(
      async (url) => [...new Uint8Array(await (await fetch(url)).arrayBuffer())],
      location,
    );
    const pdf = await getDocument({ data: new Uint8Array(bytes), verbosity: 0 }).promise;
    let text = "";
    let images = 0;
    for (let number = 1; number <= pdf.numPages; number++) {
      const sheet = await pdf.getPage(number);
      const { items } = await sheet.getTextContent();
      text += items.map((item) => ("str" in item ? item.str : "")).join("");
      const { fnArray } = await sheet.getOperatorList();
      images += fnArray.filter((operator) => operator === OPS.paintImageXObject).length;
    }
    expect(text).toContain(place);
    expect(images).toBe(1); // the image left out is not there
    expectNoSecret("PDF text", text);
    expectNoSecret("PDF metadata", JSON.stringify(await pdf.getMetadata()));
    expect(await pdf.getAttachments()).toBeNull();
  });

  expect(visitor.errors).toEqual([]);
  await visitor.context.close();
});
