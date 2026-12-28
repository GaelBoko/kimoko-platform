// E12.5a: the way to the publication, from the screen of the document.
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DOC } from "../documentsFixtures";
import { problem } from "../importsFixtures";
import { json, resetBetweenTests } from "../support";
import { P2, REQ, request } from "./fixtures";
import { open, reads, SCREEN, withdrawn } from "./portalWorld";

resetBetweenTests();

describe("the way to the publication, from the document (E12.5a)", () => {
  const see = () => screen.findByRole("link", { name: "Voir la publication" });

  it("a reader without `can.update`: sees it, prepares nothing", async () => {
    const fetch = open(`/documents/${DOC}`, { author: false });
    expect((await see()).getAttribute("href")).toBe(SCREEN);
    expect(screen.queryByRole("link", { name: "Préparer une publication" })).toBeNull();
    expect(reads(fetch, "/publication-requests")).toBe(0);
  });

  it("the author, once withdrawn: sees it by its request, or prepares another", async () => {
    open(`/documents/${DOC}`, { publications: [withdrawn()] });
    expect((await see()).getAttribute("href")).toBe(`${SCREEN}?request=${REQ}`);
    expect(screen.getByRole("link", { name: "Préparer une publication" })).toBeTruthy();
  });

  it("an archivist who is not the author is not told « pas publié » of a published document", async () => {
    open(`/documents/${DOC}`, { author: false, canUpdate: true });
    await see();
    expect(screen.queryByText(/n'est pas publié/)).toBeNull();
  });

  it("an archivist who may change the document: only its author prepares a publication", async () => {
    const fetch = open(`/documents/${DOC}`, { author: false, canUpdate: true, publications: [] });
    await screen.findByText("Ce document n'est pas publié.");
    expect(screen.queryByRole("link", { name: "Préparer une publication" })).toBeNull();
    expect(reads(fetch, "/publication-requests")).toBe(0);
  });

  it("a reader, nothing published: said", async () => {
    open(`/documents/${DOC}`, { author: false, publications: [] });
    expect(await screen.findByText("Ce document n'est pas publié.")).toBeTruthy();
  });

  it("a reader, unreadable list: Réessayer gives its focus to the entry", async () => {
    let failed = true;
    open(`/documents/${DOC}`, {
      author: false,
      answer: (path) => (failed && path === "/api/v1/publications" ? problem(503, "DOWN") : null),
    });
    await screen.findByText(/La publication n'a pas pu être chargée/);
    const button = screen.getByRole("button", { name: "Réessayer" });
    button.focus();
    failed = false;
    fireEvent.click(button);
    const link = await see();
    expect(document.activeElement?.className).toBe("pub-entry");
    expect(document.activeElement?.contains(link)).toBe(true);
  });

  it("the author, once withdrawn, with a request under way: leads to it", async () => {
    open(`/documents/${DOC}`, {
      publications: [withdrawn()],
      answer: (path) =>
        path === "/api/v1/publication-requests"
          ? json({ items: [request({ id: P2 })], next_cursor: null })
          : null,
    });
    const link = await screen.findByRole("link", { name: "Voir la demande de publication" });
    expect(link.getAttribute("href")).toBe(`${SCREEN}?request=${P2}`);
    expect(screen.queryByRole("link", { name: "Préparer une publication" })).toBeNull();
  });
});
