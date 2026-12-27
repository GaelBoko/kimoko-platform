// A request made outside the screen: the whole document less one block. Saving it from the screen
// must not publish that block (INV-3).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { DOC } from "../documentsFixtures";
import {
  expectAccessible,
  fakeClient,
  json,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "../support";
import { P1, P2, pages, publicationApi, REQ, request } from "./fixtures";

resetBetweenTests();

const B1 = "0193a000-0000-7000-8000-0000000000b1";
const B2 = "0193a000-0000-7000-8000-0000000000b2";
const REQUEST_PATH = `/api/v1/publication-requests/${REQ}`;
const PATH = `/documents/${DOC}/publication?request=${REQ}`;

const block = (id: string, position: number, text: string) => ({
  id,
  position,
  type: "text",
  text_plain: text,
  caption: null,
  language: "fr",
  sensitivity: "none",
  unsourced: false,
});
const SCOPE = [
  { type: "document" as const, excluded: false },
  { type: "block" as const, block_id: B2, excluded: true },
];

it("the block left out stays out when the request is saved, and can be taken back in", async () => {
  const record = request({
    scope: SCOPE,
    resolved_scope: {
      pages: [
        { page_id: P1, number: 1, blocks: [B1] },
        { page_id: P2, number: 2, blocks: "all" },
      ],
      excluded_pages: [],
      future_pages_included: true,
    },
  });
  const bodies: { scope: unknown; include_future_pages: boolean }[] = [];
  serve(
    publicationApi((req, path) => {
      if (path === `/api/v1/pages/${P1}`) {
        return json({ ...pages[0], blocks: [block(B1, 1, "Publié"), block(B2, 2, "Réservé")] });
      }
      if (path !== REQUEST_PATH) return null;
      if (req.method === "PATCH") {
        void req
          .clone()
          .json()
          .then((body: (typeof bodies)[number]) => bodies.push(body));
      }
      return json(record, 200, { ETag: '"r1"' });
    }),
  );
  window.history.replaceState(null, "", PATH);
  renderApp(fakeClient(signedIn()), PATH);

  const tree = within(await screen.findByRole("list", { name: "Pages archivées" }));
  const first = within(tree.getByRole("group", { name: "Page 1 : Arrivée au village" }));
  const second = within(tree.getByRole("group", { name: "Page 2 : Le marché" }));
  // Said before the page is opened, and only for that page.
  expect(first.getByRole<HTMLInputElement>("checkbox").indeterminate).toBe(true);
  expect(second.getByRole<HTMLInputElement>("checkbox").indeterminate).toBe(false);

  const save = async (title: string) => {
    fireEvent.change(screen.getByLabelText(/^Titre public/), { target: { value: title } });
    const sent = bodies.length;
    fireEvent.click(screen.getByRole("button", { name: /^Enregistrer/ }));
    await waitFor(() => expect(bodies).toHaveLength(sent + 1));
    return bodies[sent];
  };
  expect(await save("Carnets relus")).toMatchObject({ scope: SCOPE, include_future_pages: true });

  fireEvent.click(first.getByRole("button", { name: "Blocs" }));
  const left = await tree.findByRole<HTMLInputElement>("checkbox", { name: /^Bloc 2/ });
  expect(left.checked).toBe(false);
  expect(tree.getByRole<HTMLInputElement>("checkbox", { name: /^Bloc 1/ }).checked).toBe(true);
  await expectAccessible();
  fireEvent.click(left);
  expect(await save("Carnets entiers")).toMatchObject({ scope: [SCOPE[0]] });
});
