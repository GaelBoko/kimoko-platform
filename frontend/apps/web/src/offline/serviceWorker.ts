// Registers the service worker and follows its versions. A page is never reloaded without its
// user asking for it: what is being typed would be lost.

/** `waiting`: a new version is ready. `elsewhere`: another tab has already switched to it. */
export type UpdateState = "none" | "waiting" | "elsewhere";

const CHECK_INTERVAL_MS = 60 * 60 * 1000;
/** The switch takes a moment. Later, it is another tab's: this one must not reload any more. */
const REQUEST_LIFETIME_MS = 10_000;

export function createUpdates({
  // Absent outside a secure context, whatever its type says.
  container = navigator.serviceWorker as ServiceWorkerContainer | undefined,
  reload = () => window.location.reload(),
  now = Date.now,
} = {}) {
  let state: UpdateState = "none";
  let registration: ServiceWorkerRegistration | undefined;
  let requestedUntil = 0;
  const listeners = new Set<() => void>();
  const set = (next: UpdateState) => {
    state = next;
    listeners.forEach((listener) => listener());
  };

  return {
    getState: () => state,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },

    async start() {
      if (container === undefined) return;
      let controlled = container.controller !== null;
      container.addEventListener("controllerchange", () => {
        // The first installation takes control of a page that had no worker: nothing to say.
        if (controlled) set("elsewhere");
        controlled = true;
        if (now() >= requestedUntil) return;
        requestedUntil = 0;
        reload();
      });

      // Storing the application must not slow down its first display.
      if (document.readyState !== "complete") {
        await new Promise((done) => window.addEventListener("load", done, { once: true }));
      }
      try {
        registration = await container.register("/sw.js");
      } catch {
        return; // The application works without it, as before.
      }
      const current = registration as ServiceWorkerRegistration | undefined;
      // Playwright blocks the workers by answering nothing, whatever the type says.
      if (current === undefined) return;
      const announce = () => {
        if (current.waiting !== null && container.controller !== null) set("waiting");
      };
      const watch = () => {
        const worker = current.installing;
        // A version that fails to install changes state too, and announces nothing.
        worker?.addEventListener("statechange", () => {
          if (worker.state === "installed") announce();
        });
      };
      announce();
      watch();
      current.addEventListener("updatefound", watch);

      // The browser only looks for a version when a page loads: a tab can stay open for days.
      let checked = now();
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState !== "visible" || !navigator.onLine) return;
        if (now() - checked < CHECK_INTERVAL_MS) return;
        checked = now();
        current.update().catch(() => undefined);
      });
    },

    /** Switches to the new version and reloads this tab, once; the others are only told. */
    apply() {
      const waiting = registration?.waiting;
      if (!waiting) return reload();
      requestedUntil = now() + REQUEST_LIFETIME_MS;
      waiting.postMessage({ type: "SKIP_WAITING" });
    },

    /** Silent until the application loads again, or until another version comes. */
    later: () => set("none"),
  };
}

export const updates = createUpdates();
