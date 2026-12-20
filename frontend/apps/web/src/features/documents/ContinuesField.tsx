// « Suite de » in the edit form: picks the document this one continues (DOM-02, E8.4). The
// choices are the documents the caller can read, first page of the list; the current
// predecessor stays selectable even when it is not in that page.
import type { components } from "@kimoko/api-private";
import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { useSession } from "../session/SessionProvider";

type Ref = components["schemas"]["DocumentRefOut"];

interface ContinuesFieldProps {
  documentId: string;
  value: string | null;
  current: Ref | null;
  onChange: (value: string | null) => void;
}

export function ContinuesField({ documentId, value, current, onChange }: ContinuesFieldProps) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const id = useId();
  const candidates = useQuery({
    queryKey: ["documents", activeOrganizationId, "continuation-candidates"],
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/documents", {
        params: { query: { mine: false, sort: "updated" } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items;
    },
  });
  const options: { id: string; title: string }[] = (candidates.data ?? []).filter(
    (item) => item.id !== documentId,
  );
  if (current !== null && !options.some((item) => item.id === current.id)) {
    options.unshift(current);
  }
  return (
    <p className="field field-wide">
      <label htmlFor={`${id}-continues`}>{t("documents.continues.field")}</label>
      <select
        id={`${id}-continues`}
        value={value ?? ""}
        onChange={(event) => onChange(event.target.value === "" ? null : event.target.value)}
      >
        <option value="">{t("documents.continues.none")}</option>
        {options.map((item) => (
          <option key={item.id} value={item.id}>
            {item.title}
          </option>
        ))}
      </select>
    </p>
  );
}
