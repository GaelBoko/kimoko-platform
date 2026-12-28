// A document: its description and what the caller may do with it (`can`, API-04).
import { Button, buttonVariants, SealBadge } from "@kimoko/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { LatestRequest } from "../publication/LatestRequest";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { Neighbours } from "./Neighbours";
import { EditDocumentForm } from "./EditDocumentForm";
import { readErrorKey } from "./errors";
import { Guests } from "./Guests";
import { SealDocument } from "./SealDocument";
import { Workshop } from "./Workshop";

export function DocumentScreen({ documentId }: { documentId: string }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId, me } = useSession();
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

  const record = document.data;
  const sealed = record?.state === "sealed";

  return (
    <div className="register-screen">
      <Link to="/documents">
        <span aria-hidden="true" className="mr-1">
          ←
        </span>
        {t("documents.back")}
      </Link>
      {document.isPending && <p role="status">{t("auth.loading")}</p>}
      {error !== null && (
        <>
          {record === undefined && <ScreenTitle title={t("documents.fallbackTitle")} />}
          <LoadError
            error={document.error}
            messageKey={error}
            onRetry={() => void document.refetch()}
          />
        </>
      )}
      {record !== undefined && (
        <>
          <div className="register-top document-head">
            <div>
              <ScreenTitle id="document-title" title={record.title} />
              <p className="document-meta">
                <span
                  className={
                    record.state === "in_construction"
                      ? "register-state"
                      : "register-state register-state-fixed"
                  }
                >
                  {sealed ? <SealBadge /> : t(`documents.state.${record.state}`)}
                </span>
                <span>{t(`documents.visibility.${record.internal_visibility}`)}</span>
                {record.doc_type !== null && <span>{record.doc_type}</span>}
                {record.is_institutional && <span>{t("documents.institutional")}</span>}
              </p>
              {record.description !== null && (
                <p className="document-description" lang={record.language}>
                  {record.description}
                </p>
              )}
            </div>
            {record.can.update === true && (
              <Button aria-expanded={editing} onClick={() => setEditing(!editing)}>
                {t(editing ? "documents.edit.close" : "documents.edit.open")}
              </Button>
            )}
          </div>
          <Neighbours continues={record.continues} followedBy={record.followed_by} />
          <p>
            <Link
              to="/documents/$documentId/timeline"
              params={{ documentId }}
              className={buttonVariants({ variant: "outline" })}
            >
              {t("documents.readInTime")}
            </Link>
          </p>
          {/* Once it has an archived page: whoever reads the document sees its publication. */}
          {record.state !== "in_construction" && (
            <LatestRequest
              documentId={documentId}
              canPrepare={record.can.update === true && record.author_id === me.data?.id}
            />
          )}
          {record.can.seal === true && !sealed && (
            <p>
              <SealDocument documentId={documentId} slug={record.slug} />
            </p>
          )}
          {record.can.update === true && !sealed && (
            <p>
              <Link
                to="/imports/new"
                search={{ document: documentId }}
                className={buttonVariants({ variant: "outline" })}
              >
                {t("imports.openHere")}
              </Link>
            </p>
          )}
          {editing && <EditDocumentForm documentId={documentId} />}
          {/* A sealed document accepts no page any more (INV-10). */}
          {sealed ? (
            <p className="register-part">{t("documents.sealedWorkshop")}</p>
          ) : (
            // One primary action: the open form takes it from "add the page".
            <Workshop
              documentId={documentId}
              primary={!editing}
              canArchive={record.can.archive_pages === true}
            />
          )}
          {record.can.invite === true && <Guests documentId={documentId} sealed={sealed} />}
        </>
      )}
    </div>
  );
}
