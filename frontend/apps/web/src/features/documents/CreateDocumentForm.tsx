// Creation of a document in construction (P1). The API derives the slug from the title.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { findMembership } from "../session/activeOrganization";
import { useSession } from "../session/SessionProvider";
import {
  documentBody,
  DocumentFields,
  type DocumentValues,
  EMPTY_DOCUMENT,
} from "./DocumentFields";
import { documentErrorKey } from "./errors";

export function CreateDocumentForm() {
  const { t } = useTranslation();
  const { api, me, activeOrganizationId } = useSession();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [values, setValues] = useState<DocumentValues>(EMPTY_DOCUMENT);
  const [institutional, setInstitutional] = useState(false);
  const intent = useIdempotencyKey();
  const roles = (me.data && findMembership(me.data, activeOrganizationId))?.roles ?? [];
  // DOM-04: institutional holdings belong to archivists and administrators; the API checks.
  const mayBeInstitutional = roles.includes("archivist") || roles.includes("org_admin");

  const create = useMutation({
    mutationFn: async (key: string) => {
      const { data, error, response } = await api.POST("/api/v1/documents", {
        params: { header: { [IDEMPOTENCY_HEADER]: key } },
        body: { ...documentBody(values), is_institutional: institutional },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: async (created) => {
      intent.renew();
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
      await navigate({ to: "/documents/$documentId", params: { documentId: created.id } });
    },
  });
  const message = create.error === null ? null : documentErrorKey(create.error);
  // A changed request is a new intent: the same key with another body would be refused.
  const edit = (change: () => void) => {
    change();
    intent.renew();
    create.reset();
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate(intent.key);
  };

  return (
    <form aria-labelledby="new-document" onSubmit={submit}>
      <h3 id="new-document">{t("documents.create.title")}</h3>
      <DocumentFields values={values} onChange={(next) => edit(() => setValues(next))} />
      {mayBeInstitutional && (
        <p>
          <label>
            <input
              type="checkbox"
              checked={institutional}
              onChange={(event) => edit(() => setInstitutional(event.target.checked))}
            />{" "}
            {t("documents.fields.is_institutional")}
          </label>
        </p>
      )}
      {message !== null && <p role="alert">{t(message)}</p>}
      <button type="submit" disabled={values.title.trim() === "" || create.isPending}>
        {t("documents.create.submit")}
      </button>
    </form>
  );
}
