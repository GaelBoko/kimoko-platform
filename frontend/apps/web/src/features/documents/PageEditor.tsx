// "Éditeur de page" (P2): title, date, section, author and blocks of a page in construction,
// saved with `If-Match` (API-03), then archived (E5.9). On a 412 the typed values stay on
// screen until the user chooses to reload.
import type { components } from "@kimoko/api-private";
import { Button, SealBadge } from "@kimoko/ui";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { ArchivePage } from "./ArchivePage";
import { Blocks } from "./Blocks";
import { documentErrorKey, readErrorKey } from "./errors";
import { DateFields } from "./DateFields";
import { CreateErratum, ErratumLinks } from "./Erratum";
import { dateValues, formatPageDate, pageDate } from "./pageDate";
import type { Passage } from "../search/passages";
import { RecognizedText } from "./RecognizedText";
import { SealRecord } from "./SealRecord";
import type { Version } from "./version";

type Page = components["schemas"]["PageDetailOut"];

export function PageEditor({
  pageId,
  passages,
}: {
  pageId: string;
  /** Words found by a search: shown marked, the first one in view (E9.3). */
  passages?: Passage[] | undefined;
}) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const [revision, setRevision] = useState(0);
  const version = useQuery({
    queryKey: ["page", activeOrganizationId, pageId],
    enabled: activeOrganizationId !== null,
    gcTime: 0,
    staleTime: Infinity,
    queryFn: async (): Promise<Version> => {
      const { data, error, response } = await api.GET("/api/v1/pages/{page_id}", {
        params: { path: { page_id: pageId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return { record: data, etag: response.headers.get("ETag") ?? "" };
    },
  });
  if (version.data === undefined) {
    const error = version.isError ? readErrorKey(version.error) : null;
    if (error === null) return <p role="status">{t("auth.loading")}</p>;
    return (
      <div className="register-screen">
        <Link to="/documents">
          <span aria-hidden="true" className="mr-1">
            ←
          </span>
          {t("documents.back")}
        </Link>
        <ScreenTitle title={t("pages.fallbackTitle")} />
        <LoadError
          error={version.error}
          messageKey={error}
          onRetry={() => void version.refetch()}
        />
      </div>
    );
  }
  const { record } = version.data;
  return (
    <div className="register-screen">
      <Link to="/documents/$documentId" params={{ documentId: record.document_id }}>
        <span aria-hidden="true" className="mr-1">
          ←
        </span>
        {t("pages.back")}
      </Link>
      <Editor
        key={revision}
        version={version.data}
        passages={passages}
        onReload={async () => {
          await version.refetch();
          setRevision((current) => current + 1);
        }}
      />
    </div>
  );
}

// The form and the blocks write the same page: they share its version, so that a write of one
// does not leave the other with an outdated `ETag`.
function Editor({
  version,
  passages,
  onReload,
}: {
  version: Version;
  passages?: Passage[] | undefined;
  onReload: () => Promise<void>;
}) {
  const [base, setBase] = useState(version);
  // One primary action: the open sheet takes it from "add the block".
  const [sheetOpen, setSheetOpen] = useState(false);
  return (
    <>
      <Form
        base={base}
        open={sheetOpen}
        onToggle={() => setSheetOpen(!sheetOpen)}
        onSaved={setBase}
        onReload={onReload}
        passages={passages}
      />
      <Blocks
        base={base}
        passages={passages}
        primary={!sheetOpen}
        onWritten={({ etag, blocks }) =>
          setBase((current) => ({ etag, record: { ...current.record, blocks } }))
        }
        onReload={onReload}
      />
      {base.record.can.archive === true && <ArchivePage base={base} onSaved={setBase} />}
      {/* A guest may prepare an erratum, not archive it (H-08): two separate rights. */}
      {base.record.can.create_erratum === true && <CreateErratum record={base.record} />}
    </>
  );
}

function valuesOf(record: Page) {
  return {
    title: record.title,
    section_label: record.section_label ?? "",
    author_label: record.author_label ?? "",
    date: dateValues(record.date),
  };
}

function Form({
  base,
  open,
  onToggle,
  onSaved,
  onReload,
  passages,
}: {
  passages?: Passage[] | undefined;
  base: Version;
  open: boolean;
  onToggle: () => void;
  onSaved: (saved: Version) => void;
  onReload: () => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const [values, setValues] = useState(() => valuesOf(base.record));
  const mutationKey = ["page-write", base.record.id];
  const busy = useIsMutating({ mutationKey }) > 0;
  const editable = base.record.can.edit === true;
  const firstField = useRef<HTMLInputElement>(null);

  // Only what the user changed is sent. An untouched date is never rewritten.
  const initial = valuesOf(base.record);
  const date = pageDate(values.date);
  const dateChanged = JSON.stringify(values.date) !== JSON.stringify(initial.date);
  const changes: components["schemas"]["PagePatch"] = {};
  if (values.title !== initial.title) changes.title = values.title.trim();
  for (const name of ["section_label", "author_label"] as const) {
    if (values[name] !== initial[name]) changes[name] = values[name].trim() || null;
  }
  if (dateChanged && date !== null) changes.date = date;
  const changed = dateChanged || Object.keys(changes).length > 0;

  const save = useMutation({
    mutationKey,
    // No automatic retry: replaying after a lost answer would report a false conflict.
    retry: false,
    mutationFn: async () => {
      const { data, error, response } = await api.PATCH("/api/v1/pages/{page_id}", {
        params: { path: { page_id: base.record.id }, header: { "If-Match": base.etag } },
        body: changes,
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return { record: data, etag: response.headers.get("ETag") ?? "" };
    },
    onSuccess: async (saved) => {
      onSaved(saved);
      setValues(valuesOf(saved.record));
      await queryClient.invalidateQueries({
        queryKey: ["pages", activeOrganizationId, saved.record.document_id],
      });
    },
  });
  const conflict = save.error instanceof ApiError && save.error.code === "VERSION_CONFLICT";
  const message = save.error === null ? null : documentErrorKey(save.error);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // aria-disabled, not disabled: the focus stays on the button while sending.
    if (!changed || date === null || busy) return;
    save.mutate();
  };
  const text = (name: "title" | "section_label" | "author_label") => (
    <p className={name === "title" ? "field field-wide" : "field"}>
      <label htmlFor={`${id}-${name}`}>{t(`pages.fields.${name}`)}</label>
      <input
        ref={name === "title" ? firstField : undefined}
        id={`${id}-${name}`}
        value={values[name]}
        maxLength={500}
        onChange={(event) => setValues({ ...values, [name]: event.target.value })}
      />
    </p>
  );
  // What the saved page says, so that a closed sheet still tells the date, section and author.
  const summary = [
    formatPageDate(base.record.date, i18n.language, (year) =>
      t("pages.date.decadeValue", { year }),
    ) ?? t("pages.date.precisions.undated"),
    base.record.section_label,
    base.record.author_label,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <>
      <div className="register-top document-head">
        <div>
          <ScreenTitle id={`${id}-heading`} title={base.record.title || t("pages.untitled")} />
          <p className="document-meta">
            {base.record.seal === null ? (
              <span className="register-state">{t("documents.state.in_construction")}</span>
            ) : (
              <SealBadge />
            )}
          </p>
        </div>
      </div>
      <ErratumLinks record={base.record} />
      {base.record.seal !== null && base.record.citation !== null ? (
        <section className="page-seal">
          <SealRecord seal={base.record.seal} citation={base.record.citation} heading="h2" />
        </section>
      ) : (
        !editable && <p className="register-note">{t("pages.readOnly")}</p>
      )}
      {/* The text read by the machine exists for an archived page only (E6.5). */}
      {base.record.seal !== null && <RecognizedText pageId={base.record.id} passages={passages} />}
      <section className="sheet">
        <button
          type="button"
          className="sheet-sum"
          aria-expanded={open}
          aria-controls={`${id}-sheet`}
          onClick={() => {
            onToggle();
            if (!open) requestAnimationFrame(() => firstField.current?.focus());
          }}
        >
          <span>{t("pages.sheet")}</span>
          <span className="sheet-what">{open ? t("pages.sheetClose") : summary}</span>
        </button>
        <form
          id={`${id}-sheet`}
          className="sheet-form"
          aria-labelledby={`${id}-heading`}
          hidden={!open}
          onSubmit={submit}
        >
          <fieldset className="stack" disabled={!editable}>
            {text("title")}
            <DateFields
              values={values.date}
              onChange={(next) => setValues({ ...values, date: next })}
            />
            {text("section_label")}
            {text("author_label")}
          </fieldset>
          {message !== null && (
            <p className="field-wide" role="alert">
              {t(message)}
            </p>
          )}
          <p className="field-wide register-ok empty:hidden" role="status">
            {save.isPending
              ? t("app.working")
              : save.isSuccess && !changed
                ? t("documents.edit.saved")
                : ""}
          </p>
          <p className="field-wide">
            {conflict ? (
              <Button onClick={() => void onReload()}>{t("documents.edit.reload")}</Button>
            ) : (
              editable && (
                <Button
                  type="submit"
                  variant="primary"
                  className="disabled:cursor-default disabled:opacity-50"
                  aria-disabled={!changed || date === null || busy}
                >
                  {t("documents.edit.save")}
                </Button>
              )
            )}
          </p>
        </form>
      </section>
    </>
  );
}
