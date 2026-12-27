// A browser that has a service worker, driven by the test.
import { vi } from "vitest";

import { createUpdates } from "../src/offline/serviceWorker";

export class FakeWorker extends EventTarget {
  postMessage = vi.fn();
}

class FakeRegistration extends EventTarget {
  waiting: FakeWorker | null = null;
  installing: FakeWorker | null = null;
  update = vi.fn().mockResolvedValue(undefined);
}

class FakeContainer extends EventTarget {
  controller: object | null = {};
  registration = new FakeRegistration();
  register = vi.fn().mockResolvedValue(this.registration);
}

export function fakeBrowser() {
  const container = new FakeContainer();
  const { registration } = container;
  const reload = vi.fn();
  const now = vi.fn(() => 0);
  const updates = createUpdates({
    container: container as unknown as ServiceWorkerContainer,
    reload,
    now,
  });
  return {
    container,
    registration,
    reload,
    now,
    updates,
    /** The browser finds a version and installs it. */
    install() {
      const worker = new FakeWorker();
      registration.installing = worker;
      registration.dispatchEvent(new Event("updatefound"));
      registration.installing = null;
      registration.waiting = worker;
      worker.dispatchEvent(new Event("statechange"));
      return worker;
    },
    /** The waiting version takes over every tab. */
    takeOver() {
      registration.waiting = null;
      container.dispatchEvent(new Event("controllerchange"));
    },
  };
}
