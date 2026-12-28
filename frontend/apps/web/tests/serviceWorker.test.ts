import { afterEach, describe, expect, it, vi } from "vitest";

import { createUpdates } from "../src/offline/serviceWorker";
import { FakeWorker, fakeBrowser } from "./serviceWorkerFake";

afterEach(() => vi.restoreAllMocks());

describe("a new version", () => {
  it("is announced once installed, without a reload", async () => {
    const { updates, install, reload } = fakeBrowser();
    await updates.start();
    expect(updates.getState()).toBe("none");
    install();
    expect(updates.getState()).toBe("waiting");
    expect(reload).not.toHaveBeenCalled();
  });

  it("is announced when it was already waiting as the page loaded", async () => {
    const { updates, registration } = fakeBrowser();
    registration.waiting = new FakeWorker();
    await updates.start();
    expect(updates.getState()).toBe("waiting");
  });

  it("says nothing of the first installation, nor of its taking control", async () => {
    const { updates, container, install, takeOver, reload } = fakeBrowser();
    container.controller = null;
    await updates.start();
    install();
    takeOver();
    expect(updates.getState()).toBe("none");
    expect(reload).not.toHaveBeenCalled();
  });

  it("reloads this tab once, when asked for", async () => {
    const { updates, install, takeOver, reload } = fakeBrowser();
    await updates.start();
    const worker = install();
    updates.apply();
    expect(worker.postMessage).toHaveBeenCalledWith({ type: "SKIP_WAITING" });
    expect(reload).not.toHaveBeenCalled();
    takeOver();
    takeOver();
    expect(reload).toHaveBeenCalledOnce();
  });

  it("only tells a tab that did not ask, which then reloads directly", async () => {
    const { updates, install, takeOver, reload } = fakeBrowser();
    await updates.start();
    install();
    takeOver();
    expect(updates.getState()).toBe("elsewhere");
    expect(reload).not.toHaveBeenCalled();
    updates.apply();
    expect(reload).toHaveBeenCalledOnce();
  });

  it("does not reload for a switch that comes too late to be the one asked for", async () => {
    const { updates, install, takeOver, reload, now } = fakeBrowser();
    await updates.start();
    install();
    updates.apply();
    now.mockReturnValue(10_000);
    takeOver();
    expect(reload).not.toHaveBeenCalled();
    expect(updates.getState()).toBe("elsewhere");
  });

  it("stays silent after Later when the next version fails to install", async () => {
    const { updates, install, failToInstall } = fakeBrowser();
    await updates.start();
    install();
    updates.later();
    failToInstall();
    expect(updates.getState()).toBe("none");
    install();
    expect(updates.getState()).toBe("waiting");
  });

  it("registers after the load, but hears of a switch made before it", async () => {
    const { updates, container, takeOver } = fakeBrowser();
    const ready = vi.spyOn(document, "readyState", "get").mockReturnValue("interactive");
    const started = updates.start();
    takeOver();
    expect(updates.getState()).toBe("elsewhere");
    expect(container.register).not.toHaveBeenCalled();
    ready.mockRestore();
    window.dispatchEvent(new Event("load"));
    await started;
    expect(container.register).toHaveBeenCalledOnce();
  });

  it("leaves the application as it was without a worker", async () => {
    const { updates, container } = fakeBrowser();
    container.register.mockRejectedValue(new Error("refused"));
    await expect(updates.start()).resolves.toBeUndefined();
    container.register.mockResolvedValue(undefined);
    await expect(updates.start()).resolves.toBeUndefined();
    await expect(createUpdates().start()).resolves.toBeUndefined();
    expect(updates.getState()).toBe("none");
  });
});

it("looks for a version on coming back to the tab, once an hour at most, never offline", async () => {
  const { updates, registration, now } = fakeBrowser();
  const onLine = vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
  registration.update.mockRejectedValue(new Error("network"));
  await updates.start();
  const comeBackAt = (minutes: number) => {
    now.mockReturnValue(minutes * 60_000);
    document.dispatchEvent(new Event("visibilitychange"));
    return registration.update.mock.calls.length;
  };
  expect(comeBackAt(59)).toBe(0);
  onLine.mockReturnValue(false);
  expect(comeBackAt(60)).toBe(0);
  onLine.mockReturnValue(true);
  expect(comeBackAt(61)).toBe(1);
  expect(comeBackAt(120)).toBe(1);
  expect(comeBackAt(121)).toBe(2);
});
