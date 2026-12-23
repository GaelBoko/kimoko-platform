// Change of a check rule: a new version of the organization's rule (PUT, no `If-Match`: ADR 0065
// §6). One `Idempotency-Key` per intent, kept for "Réessayer" after a lost answer or a 5xx,
// renewed after a success, any 4xx, or a change of the entry. Never queued nor replayed: a write
// without the network fails at once (`networkMode: "always"`, CLAUDE.md §10.1).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef } from "react";

import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import { policyErrorKey, policyRefusal } from "./errors";
import type { Policy, PolicyBody } from "./policies";
import { policiesKey } from "./queries";

export interface SaveVariables {
  code: string;
  body: PolicyBody;
}

export function useSavePolicy() {
  const { api, activeOrganizationId: org } = useSession();
  const queryClient = useQueryClient();
  const key = useRef(newIdempotencyKey());
  const renew = useCallback(() => {
    key.current = newIdempotencyKey();
  }, []);

  const save = useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: async ({ code, body }: SaveVariables): Promise<Policy> => {
      const { data, error, response } = await api.PUT("/api/v1/admin/publication-policies/{code}", {
        params: { path: { code }, header: { [IDEMPOTENCY_HEADER]: key.current } },
        body,
      });
      if (data === undefined) {
        if (response.status < 500) renew();
        throw policyRefusal(response.status, error);
      }
      renew();
      return data;
    },
    onSuccess: async (policy) => {
      queryClient.setQueryData<{ items: Policy[] }>(policiesKey(org), (list) =>
        list === undefined
          ? list
          : { items: list.items.map((item) => (item.code === policy.code ? policy : item)) },
      );
      await queryClient.invalidateQueries({ queryKey: policiesKey(org) });
    },
    onError: async (error, { code }) => {
      // Awaited: the form reads the list again before saying what happened.
      if (policyErrorKey(error, code).reread) {
        await queryClient.invalidateQueries({ queryKey: policiesKey(org) });
      }
    },
  });

  return { save, renew };
}
