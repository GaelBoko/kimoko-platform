// "Éditeur de page" (P2): title, date, section, author and blocks of a page in construction,
// saved with `If-Match` (API-03). Archiving comes with E5. On a 412 the typed values stay on
// screen until the user chooses to reload.
import type { components } from "@kimoko/api-private";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { Blocks } from "./Blocks";
import { documentErrorKey, readErrorKey } from "./errors";
import { DateFields } from "./DateFields";
import { dateValues, pageDate } from "./pageDate";
import type { Version } from "./version";

type Page = components["schemas"]["PageDetailOut"];

export function PageEditor({ pageId }: { pageId: string }) {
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
      <>
        <Link to="/documents">{t("documents.back")}</Link>
        <ScreenTitle title={t("pages.fallbackTitle")} />
        <LoadError
          error={version.error}
          messageKey={error}
          onRetry={() => void version.refetch()}
        />
      </>
    );
  }
  const { record } = version.data;
  return (
    <>
      <Link to="/documents/$documentId" params={{ documentId: record.document_id }}>
        {t("pages.back")}
      </Link>
      <Editor
        key={revision}
        version={version.data}
        onReload={async () => {
          await version.refetch();
          setRevision((current) => current + 1);
        }}
      />
    </>
  );
}

// The form and the blocks write the same page: they share its version, so that a write of one
// does not leave the other with an outdated `ETag`.
function Editor({ version, onReload }: { version: Version; onReload: () => Promise<void> }) {
  const [base, setBase] = useState(version);
  return (
    <>
      <Form base={base} onSaved={setBase} onReload={onReload} />
      <Blocks
        base={base}
        onWritten={({ etag, blocks }) =>
          setBase((current) => ({ etag, record: { ...current.record, blocks } }))
        }
        onReload={onReload}
      />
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
  onSaved,
  onReload,
}: {
  base: Version;
  onSaved: (saved: Version) => void;
  onReload: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const [values, setValues] = useState(() => valuesOf(base.record));
  const mutationKey = ["page-write", base.record.id];
  const busy = useIsMutating({ mutationKey }) > 0;
  const editable = base.record.can.edit === true;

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
    save.mutate();
  };
  const text = (name: "title" | "section_label" | "author_label") => (
    <p className="field">
      <label htmlFor={`${id}-${name}`}>{t(`pages.fields.${name}`)}</label>
      <input
        id={`${id}-${name}`}
        value={values[name]}
        maxLength={500}
        onChange={(event) => setValues({ ...values, [name]: event.target.value })}
      />
    </p>
  );

  return (
    <section aria-labelledby={`${id}-heading`}>
      <ScreenTitle id={`${id}-heading`} title={base.record.title || t("pages.untitled")} />
      {!editable && <p>{t("pages.readOnly")}</p>}
      <form aria-labelledby={`${id}-heading`} onSubmit={submit}>
        <fieldset className="stack" disabled={!editable}>
          {text("title")}
          <DateFields
            values={values.date}
            onChange={(next) => setValues({ ...values, date: next })}
          />
          {text("section_label")}
          {text("author_label")}
        </fieldset>
        {message !== null && <p role="alert">{t(message)}</p>}
        {save.isSuccess && !changed && <p role="status">{t("documents.edit.saved")}</p>}
        {conflict ? (
          <button type="button" onClick={() => void onReload()}>
            {t("documents.edit.reload")}
          </button>
        ) : (
          editable && (
            <button type="submit" disabled={!changed || date === null || busy}>
              {t("documents.edit.save")}
            </button>
          )
        )}
      </form>
    </section>
  );
}
