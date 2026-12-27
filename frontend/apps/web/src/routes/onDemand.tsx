// Screens loaded on demand. A new version may have replaced the file of a screen: the library
// would then reload the page by itself, and lose what another part of it holds. Here the reload
// is always asked for.
import { Button } from "@kimoko/ui";
import { type ErrorComponentProps, lazyRouteComponent } from "@tanstack/react-router";
import { type ReactNode, useEffect, useId } from "react";
import { useTranslation } from "react-i18next";

import { useOnline } from "../features/imports/useOnline";
import { ScreenTitle } from "../features/session/ScreenTitle";

/** An object, so that a test can replace it. */
export const page = { reload: () => window.location.reload() };

class ScreenLoadError extends Error {
  constructor(
    readonly forget: () => void,
    cause: unknown,
  ) {
    // The library recognizes the messages of the browsers, and reloads: not this one.
    super("The screen could not be loaded", { cause });
  }
}

/** The component `name` of a module, loaded at its first display. */
export function onDemand<Name extends string, Module extends Record<Name, unknown>>(
  load: () => Promise<Module>,
  name: Name,
): Module[Name] {
  // `lazyRouteComponent` remembers its failure: it is made again, so that coming back retries.
  const create = () =>
    lazyRouteComponent(async () => {
      try {
        return { default: (await load())[name] as (props: object) => ReactNode };
      } catch (cause) {
        throw new ScreenLoadError(() => {
          Current = create();
        }, cause);
      }
    });
  let Current = create();
  const OnDemand = (props: object) => <Current {...props} />;
  // `preload`: a route waits for its screen, the previous one staying on display meanwhile.
  return Object.assign(OnDemand, { preload: async () => Current.preload?.() }) as Module[Name];
}

export function ScreenError({ error }: ErrorComponentProps) {
  // Any other error goes on to the boundary above, as without this component.
  if (!(error instanceof ScreenLoadError)) throw error;
  return <ScreenNotLoaded error={error} />;
}

function ScreenNotLoaded({ error }: { error: ScreenLoadError }) {
  const { t } = useTranslation();
  const online = useOnline();
  const reasonId = useId();
  useEffect(() => error.forget(), [error]);
  return (
    <div role="alert">
      <ScreenTitle title={t("update.screenError")} />
      <p>{t("update.screenReload")}</p>
      {!online && <p id={reasonId}>{t("update.screenOffline")}</p>}
      <Button
        aria-disabled={!online || undefined}
        aria-describedby={online ? undefined : reasonId}
        onClick={() => {
          if (navigator.onLine) page.reload();
        }}
      >
        {t("update.reload")}
      </Button>
    </div>
  );
}
