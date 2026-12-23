// Read of the check rules of the active organization. Rights are the API's (`policy.manage`).
import { useQuery } from "@tanstack/react-query";

import { ApiError, codeOf } from "../../api/client";
import { useSession } from "../session/SessionProvider";

export const policiesKey = (org: string | null) => ["publication-policies", org];

export function usePolicies() {
  const { api, activeOrganizationId } = useSession();
  return useQuery({
    queryKey: policiesKey(activeOrganizationId),
    enabled: activeOrganizationId !== null,
    // Offline, the read fails at once and the rules already read stay shown.
    networkMode: "always",
    // `networkMode: "always"` turns it off by default: read again when the network comes back.
    refetchOnReconnect: true,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/admin/publication-policies");
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
  });
}
