// A document: its description and what the caller may do with it (`can`, API-04).
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { EditDocumentForm } from "./EditDocumentForm";
import { readErrorKey } from "./errors";
import { Guests } from "./Guests";
import { Workshop } from "./Workshop";

export function DocumentScreen({ documentId }: { documentId: string }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const [editing, setEditing] = useState(false);
  const document = useQuery({
    queryKey: ["document", activeOrganizationId, documentId],
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/documents/{document_id}", {
        params: { path: { document_id: documentId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
  });
  const error = document.isError ? readErrorKey(document.error) : null;

  return (
    <>
      <Link to="/documents">{t("documents.back")}</Link>
      {document.isPending && <p role="status">{t("auth.loading")}</p>}
      {error !== null && (
        <>
          {document.data === undefined && <ScreenTitle title={t("documents.fallbackTitle")} />}
          <LoadError
            error={document.error}
            messageKey={error}
            onRetry={() => void document.refetch()}
          />
        </>
      )}
      {document.data !== undefined && (
        <section aria-labelledby="document-title">
          <ScreenTitle id="document-title" title={document.data.title} />
          <p className="muted">
            {t(`documents.state.${document.data.state}`)} ·{" "}
            {t(`documents.visibility.${document.data.internal_visibility}`)}
          </p>
          {document.data.description !== null && <p>{document.data.description}</p>}
          {document.data.can.update === true && (
            <button type="button" aria-expanded={editing} onClick={() => setEditing(!editing)}>
              {t(editing ? "documents.edit.close" : "documents.edit.open")}
            </button>
          )}
          {editing && <EditDocumentForm documentId={documentId} />}
        </section>
      )}
      {/* A sealed document accepts no page any more (INV-10). */}
      {document.data !== undefined && document.data.state !== "sealed" && (
        <Workshop documentId={documentId} />
      )}
      {document.data !== undefined && document.data.can.invite === true && (
        <Guests documentId={documentId} sealed={document.data.state === "sealed"} />
      )}
    </>
  );
}
