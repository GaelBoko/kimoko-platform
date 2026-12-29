import { waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import * as local from "../src/offline/localData";
import { documentsApi, ME, ORG } from "./documentsFixtures";
import { fakeClient, renderApp, resetBetweenTests, serve, signedIn } from "./support";

resetBetweenTests();

it("remembers the person and the active organization once the session knows them", async () => {
  const remember = vi.spyOn(local, "rememberPerson").mockResolvedValue(undefined);
  serve(documentsApi());
  renderApp(fakeClient(signedIn()));
  await waitFor(() => expect(remember).toHaveBeenCalledWith({ userId: ME, organizationId: ORG }));
  expect(remember).toHaveBeenCalledTimes(1);
});
