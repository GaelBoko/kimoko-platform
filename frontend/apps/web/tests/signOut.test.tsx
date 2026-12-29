import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import * as local from "../src/offline/localData";
import { documentsApi, ME } from "./documentsFixtures";
import {
  expectAccessible,
  fakeClient,
  renderApp,
  resetBetweenTests,
  serve,
  setNetwork,
  signedIn,
} from "./support";

const TITLE = "Des collectes ne sont pas envoyées";
const ERASE_FAILED = /^Les données de cet appareil n'ont pas pu être effacées/;

resetBetweenTests();
beforeEach(() => {
  vi.spyOn(local, "rememberPerson").mockResolvedValue(undefined);
});

async function open(unsent: Awaited<ReturnType<typeof local.countUnsentDrafts>>, erased = true) {
  const count = vi.spyOn(local, "countUnsentDrafts").mockResolvedValue(unsent);
  const erase = vi.spyOn(local, "eraseLocalData").mockResolvedValue(erased);
  serve(documentsApi());
  const client = fakeClient(signedIn());
  renderApp(client);
  const button = await screen.findByRole("button", { name: "Se déconnecter" });
  return { client, count, erase, button };
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const text = async () =>
  (await screen.findByRole("alertdialog", { name: TITLE })).querySelector("p")?.textContent;

it("erases the device, then leaves, when everything was sent", async () => {
  const { client, count, erase, button } = await open({ total: 0, others: 0 });
  fireEvent.click(button);
  fireEvent.click(button);
  await waitFor(() => expect(client.signoutRedirect).toHaveBeenCalledTimes(1));
  expect(count).toHaveBeenCalledWith(ME);
  expect(erase).toHaveBeenCalledTimes(1);
  const [erasedAt] = erase.mock.invocationCallOrder;
  expect(erasedAt).toBeLessThan(vi.mocked(client.signoutRedirect).mock.invocationCallOrder[0] ?? 0);
  expect(screen.queryByRole("alertdialog")).toBeNull();
});

it("warns before losing drafts: going back erases nothing", async () => {
  const { client, erase, button } = await open({ total: 2, others: 0 });
  button.focus();
  fireEvent.click(button);
  expect(await text()).toBe(
    "Cet appareil garde 2 documents collectés qui ne sont pas envoyés à Kimoko. Si vous vous " +
      "déconnectez, ils sont effacés définitivement : il n'en existe pas d'autre copie.",
  );
  await expectAccessible();
  const back = screen.getByRole("button", { name: "Revenir" });
  await waitFor(() => expect(document.activeElement).toBe(back));
  fireEvent.click(back);
  await waitFor(() => expect(document.activeElement).toBe(button));
  expect(erase).not.toHaveBeenCalled();
  expect(client.signoutRedirect).not.toHaveBeenCalled();

  fireEvent.click(button);
  await text();
  click("Effacer et se déconnecter");
  await waitFor(() => expect(client.signoutRedirect).toHaveBeenCalledTimes(1));
  expect(erase).toHaveBeenCalledTimes(1);
});

it.each([
  [
    { total: 3, others: 1 },
    /copie\. Certaines ont été saisies par une autre personne sur cet appareil : elles seront effacées aussi\.$/,
  ],
  [{ total: 1, others: 0 }, /^Cet appareil garde 1 document collecté .* il est effacé .* copie\.$/],
  [{ total: 1, others: 1 }, /copie\. Il a été saisi par une autre personne sur cet appareil\.$/],
  [null, /^Kimoko n'a pas pu vérifier si cet appareil garde des collectes non envoyées\./],
])("says what would be lost: %o", async (unsent, expected) => {
  const { erase, button } = await open(unsent);
  fireEvent.click(button);
  expect(await text()).toMatch(expected);
  expect(erase).not.toHaveBeenCalled();
});

it("erases nothing when the identity service does not answer", async () => {
  const { client, erase, button } = await open({ total: 1, others: 0 });
  vi.mocked(client.reachable).mockResolvedValue(false);
  fireEvent.click(button);
  await text();
  click("Effacer et se déconnecter");
  await screen.findByText("Le service de connexion ne répond toujours pas.");
  expect(erase).not.toHaveBeenCalled();
});

it("cannot confirm once the network is lost", async () => {
  const { client, erase, button } = await open({ total: 1, others: 0 });
  fireEvent.click(button);
  await text();
  setNetwork(false);
  click("Effacer et se déconnecter");
  await act(() => Promise.resolve());
  expect(screen.queryByRole("alertdialog")).not.toBeNull();
  expect(client.reachable).not.toHaveBeenCalled();
  expect(erase).not.toHaveBeenCalled();
  // TanStack Query remembers the state of the network from one test to the next.
  setNetwork(true);
});

it("stays when erasing fails, and leaves at the next click unless new drafts came", async () => {
  const { client, count, button } = await open({ total: 1, others: 0 }, false);
  fireEvent.click(button);
  await text();
  click("Effacer et se déconnecter");
  await screen.findByText(ERASE_FAILED);
  expect(client.signoutRedirect).not.toHaveBeenCalled();

  count.mockResolvedValue({ total: 2, others: 0 });
  fireEvent.click(button);
  await text();
  click("Revenir");
  count.mockResolvedValue({ total: 1, others: 0 });
  await waitFor(() => expect(button.getAttribute("aria-disabled")).toBe("false"));
  fireEvent.click(button);
  await waitFor(() => expect(client.signoutRedirect).toHaveBeenCalledTimes(1));
});

it("erases nothing when the session expires", async () => {
  const { erase } = await open({ total: 1, others: 0 });
  serve(() => new Response(null, { status: 401 }));
  fireEvent.click(screen.getByRole("link", { name: "Mes documents" }));
  await screen.findByText(/^Votre session a expiré/);
  expect(erase).not.toHaveBeenCalled();
});
