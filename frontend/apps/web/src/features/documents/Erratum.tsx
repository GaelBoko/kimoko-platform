// Erratum (P7, E8.2, R3): an archived page is never changed (INV-1); it is corrected by a new
// page in construction at the end of the document, which points to it. The links shown come from
// the server only: `errata` lists the archived errata, `corrects_page` the corrected page
// (API_SPECIFICATION.md §9.4); nothing else is inferred.
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { Fragment } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { useOnline } from "../imports/useOnline";
import { useSession } from "../session/SessionProvider";

type Page = components["schemas"]["PageDetailOut"];

const KNOWN_ERRORS = ["ERRATUM_TARGET_INVALID", "DOCUMENT_SEALED", "FORBIDDEN_ACTION", "NOT_FOUND"];

function errorKey(error: unknown): string {
  const code = error instanceof ApiError ? error.code : null;
  if (error instanceof ApiError && error.status === 404) return "erratum.errors.NOT_FOUND";
  return code !== null && KNOWN_ERRORS.includes(code)
    ? `erratum.errors.${code}`
    : "erratum.errors.generic";
}

/** "Corrige la page n" on an erratum, "Un erratum existe : voir page n" on a corrected page. */
export function ErratumLinks({ record }: { record: Page }) {
  const { t } = useTranslation();
  const errata = [...record.errata].sort((a, b) => a.number - b.number);
  const pageLink = (id: string, number: number) => (
    <Link to="/pages/$pageId" params={{ pageId: id }}>
      {t("erratum.page", { number })}
    </Link>
  );
  return (
    <>
      {record.corrects_page !== null && (
        <p className="register-note erratum-note">
          {t("erratum.corrects")} {pageLink(record.corrects_page.id, record.corrects_page.number)}
        </p>
      )}
      {errata.length > 0 && (
        <p className="register-note erratum-note">
          {t("erratum.exists", { count: errata.length })}{" "}
          {errata.map((erratum, index) => (
            <Fragment key={erratum.page_id}>
              {index > 0 && ", "}
              {pageLink(erratum.page_id, erratum.number)}
            </Fragment>
          ))}
        </p>
      )}
    </>
  );
}

/** "Préparer un erratum", offered when `can.create_erratum`: opens the editor on the draft. */
export function CreateErratum({ record }: { record: Page }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const online = useOnline();
  const { key, renew } = useIdempotencyKey();

  const create = useMutation({
    // A replay after a lost answer sends the same key: the server answers the same draft.
    retry: false,
    mutationFn: async (): Promise<Page> => {
      const { data, error, response } = await api.POST("/api/v1/pages/{page_id}/errata", {
        params: { path: { page_id: record.id }, header: { [IDEMPOTENCY_HEADER]: key } },
        body: {},
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
    onSuccess: async (draft) => {
      await queryClient.invalidateQueries({
        queryKey: ["pages", activeOrganizationId, record.document_id],
      });
      await queryClient.invalidateQueries({
        queryKey: ["document", activeOrganizationId, record.document_id],
      });
      void navigate({ to: "/pages/$pageId", params: { pageId: draft.id } });
    },
    // The server answered: the next click is a new intent.
    onError: (error) => {
      if (error instanceof ApiError) renew();
    },
  });

  return (
    <section className="archive-entry" aria-labelledby="erratum-entry-title">
      <h2 id="erratum-entry-title">{t("erratum.title")}</h2>
      <p className="muted">{t("erratum.intro")}</p>
      <Button
        aria-disabled={!online || create.isPending}
        onClick={() => online && !create.isPending && create.mutate()}
      >
        {t("erratum.create")}
      </Button>
      <p role="status" className="empty:hidden">
        {create.isPending ? t("app.working") : !online ? t("erratum.offline") : ""}
      </p>
      {create.error !== null && <p role="alert">{t(errorKey(create.error))}</p>}
    </section>
  );
}
