// The file of a screen is gone, or the network is: the page is reloaded on a click only.
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { onDemand, page, ScreenError } from "../src/routes/onDemand";
import { expectAccessible, resetBetweenTests } from "./support";

resetBetweenTests();

const load = vi.fn();
const reload = vi.fn();
const MESSAGE = "Cet écran n'a pas pu être chargé";

beforeEach(() => {
  load.mockReset().mockRejectedValue(
    // The message of Chrome, on which the library reloads the page.
    new TypeError("Failed to fetch dynamically imported module: https://app.test/assets/a.js"),
  );
  page.reload = reload.mockReset();
  window.sessionStorage.clear();
});

/** `nested`: the screen is drawn by the component of the route, as most of them are. */
function open(path: string, nested = false) {
  const Screen = onDemand(load as () => Promise<{ Screen: () => JSX.Element }>, "Screen");
  const root = createRootRoute();
  const route = (path: string, component: () => JSX.Element) =>
    createRoute({ getParentRoute: () => root, path, component });
  const router = createRouter({
    routeTree: root.addChildren([
      route("/", () => <p>Accueil</p>),
      route("/late", nested ? () => <Screen /> : Screen),
      route("/broken", () => {
        throw new Error("broken");
      }),
    ]),
    history: createMemoryHistory({ initialEntries: [path] }),
    defaultErrorComponent: ScreenError,
  });
  render(<RouterProvider router={router} />);
  return (to: string) => act(() => void router.navigate({ to }));
}

it.each([false, true])("reloads on a click only (nested: %s)", async (nested) => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  open("/late", nested);
  expect(await screen.findByRole("heading", { level: 1, name: MESSAGE })).toBeTruthy();
  await waitFor(() => expect(document.title).toBe(`${MESSAGE} · Kimoko`));
  await expectAccessible();
  expect(window.sessionStorage.length).toBe(0);
  const button = screen.getByRole("button", { name: "Recharger" });
  const onLine = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  act(() => void window.dispatchEvent(new Event("offline")));
  expect(button.getAttribute("aria-disabled")).toBe("true");
  expect(screen.getByText(/pour ouvrir cet écran\.$/)).toBeTruthy();
  fireEvent.click(button);
  expect(reload).not.toHaveBeenCalled();
  onLine.mockReturnValue(true);
  act(() => void window.dispatchEvent(new Event("online")));
  fireEvent.click(button);
  expect(reload).toHaveBeenCalledOnce();
});

it.each([false, true])("opens the screen on coming back to it (nested: %s)", async (nested) => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const go = open("/late", nested);
  await screen.findByRole("alert");
  go("/");
  expect(await screen.findByText("Accueil")).toBeTruthy();
  go("/late");
  await screen.findByRole("alert");
  go("/");
  load.mockResolvedValue({ Screen: () => <p>Écran</p> });
  go("/late");
  expect(await screen.findByText("Écran")).toBeTruthy();
});

it("leaves the other errors to the boundary above", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  open("/broken");
  expect(await screen.findByText("Something went wrong!")).toBeTruthy();
  expect(screen.queryByText(MESSAGE)).toBeNull();
});
