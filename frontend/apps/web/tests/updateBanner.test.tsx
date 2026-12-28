import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { updates } from "../src/offline/serviceWorker";
import { documentsApi, openDocuments } from "./documentsFixtures";
import {
  expectAccessible,
  fakeClient,
  renderApp,
  resetBetweenTests,
  serve,
  signedIn,
} from "./support";
import { fakeBrowser } from "./serviceWorkerFake";

resetBetweenTests();

let browser: ReturnType<typeof fakeBrowser>;
beforeEach(async () => {
  browser = fakeBrowser();
  Object.assign(updates, browser.updates);
  await updates.start();
  serve(documentsApi());
});

const READY = "Une nouvelle version de Kimoko est prête.";
const banner = () => screen.queryByText(READY);
const button = (name: string) => screen.getByRole("button", { name });

/** Signed in, a version installed, and the screen changed: the banner is there. */
async function showBanner() {
  renderApp(fakeClient(signedIn()));
  await screen.findByRole("link", { name: "Mes documents" });
  act(() => void browser.install());
  expect(banner()).toBeNull();
  // Empty, and there before its text: the text is announced.
  const region = within(screen.getByRole("main")).getByRole("status");
  await openDocuments();
  await waitFor(() => expect(region.textContent).toContain(READY));
}

it("waits for a change of screen, and leaves until another version comes", async () => {
  await showBanner();
  await expectAccessible();
  fireEvent.click(button("Plus tard"));
  expect(banner()).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("main"));
  fireEvent.click(screen.getByRole("link", { name: "Accueil" }));
  await screen.findByRole("heading", { level: 1, name: /^Bonjour/ });
  expect(banner()).toBeNull();
  act(() => void browser.install());
  await openDocuments();
  await waitFor(() => expect(banner()).toBeTruthy());
});

it("is there from the first screen when the version was already waiting", async () => {
  browser.install();
  renderApp(fakeClient(signedIn()));
  expect(await screen.findByText(READY)).toBeTruthy();
});

it("reloads after the confirmation only", async () => {
  await showBanner();
  fireEvent.click(button("Mettre à jour"));
  const dialog = screen.getByRole("alertdialog", { name: "Recharger l'application ?" });
  await expectAccessible();
  expect(browser.registration.waiting?.postMessage).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Recharger" }));
  act(() => browser.takeOver());
  expect(browser.reload).toHaveBeenCalledOnce();
});

it("does not reload offline, and says why", async () => {
  await showBanner();
  fireEvent.click(button("Mettre à jour"));
  const onLine = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  // The network leaves before the browser says so, then it does.
  const waiting = browser.registration.waiting;
  fireEvent.click(button("Recharger"));
  expect(waiting?.postMessage).not.toHaveBeenCalled();
  act(() => void window.dispatchEvent(new Event("offline")));
  fireEvent.click(button("Mettre à jour"));
  expect(screen.getByText(/^Vous êtes hors connexion : .* pour mettre à jour/)).toBeTruthy();
  expect(button("Recharger").getAttribute("aria-disabled")).toBe("true");
  fireEvent.click(button("Recharger"));
  expect(screen.getByRole("alertdialog")).toBeTruthy();
  expect(waiting?.postMessage).not.toHaveBeenCalled();
  // TanStack Query remembers the network from one test to the next.
  onLine.mockReturnValue(true);
  act(() => void window.dispatchEvent(new Event("online")));
});

it("tells the other tabs, at their next screen, without reloading them", async () => {
  await showBanner();
  act(() => browser.takeOver());
  expect(banner()).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Accueil" }));
  expect(await screen.findByText(/^Kimoko a été mis à jour dans un autre onglet/)).toBeTruthy();
  expect(browser.reload).not.toHaveBeenCalled();
  fireEvent.click(button("Recharger"));
  fireEvent.click(
    within(screen.getByRole("alertdialog")).getByRole("button", { name: "Recharger" }),
  );
  expect(browser.reload).toHaveBeenCalledOnce();
});
