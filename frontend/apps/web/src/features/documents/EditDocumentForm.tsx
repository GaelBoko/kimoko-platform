// Modification of a document with `If-Match` (API-03). The form keeps the version it was opened
// on: if someone else saved meanwhile, the API answers 412 and the typed values stay on screen
// until the user chooses to reload.
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { useSession } from "../session/SessionProvider";
import { ContinuesField } from "./ContinuesField";
import { documentBody, DocumentFields, type DocumentValues } from "./DocumentFields";
import { documentErrorKey, firstFieldError, PatchError } from "./errors";

type Detail = components["schemas"]["DocumentDetailOut"];

interface Version {
  record: Detail;
  etag: string;
}

export function EditDocumentForm({ documentId }: { documentId: string }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const [revision, setRevision] = useState(0);
  // Its own cache entry, dropped on close: the form always starts from a fresh version.
  const version = useQuery({
    queryKey: ["document", activeOrganizationId, documentId, "edit"],
    enabled: activeOrganizationId !== null,
    gcTime: 0,
    staleTime: Infinity,
    queryFn: async (): Promise<Version> => {
      const { data, error, response } = await api.GET("/api/v1/documents/{document_id}", {
        params: { path: { document_id: documentId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return { record: data, etag: response.headers.get("ETag") ?? "" };
    },
  });
  if (version.data === undefined) {
    const error = version.isError ? documentErrorKey(version.error) : null;
    return error === null ? (
      <p role="status">{t("auth.loading")}</p>
    ) : (
      <p role="alert">{t(error)}</p>
    );
  }
  return (
    <Form
      key={revision}
      version={version.data}
      onReload={async () => {
        await version.refetch();
        setRevision((current) => current + 1);
      }}
    />
  );
}

function valuesOf(record: Detail): DocumentValues {
  return {
    title: record.title,
    description: record.description ?? "",
    category: record.category ?? "",
    doc_type: record.doc_type ?? "",
    language: record.language,
    internal_visibility: record.internal_visibility,
  };
}

function Form({ version, onReload }: { version: Version; onReload: () => Promise<void> }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const queryClient = useQueryClient();
  const id = useId();
  const [base, setBase] = useState(version);
  const [values, setValues] = useState(() => valuesOf(version.record));
  const [slug, setSlug] = useState(version.record.slug);
  const [continues, setContinues] = useState(version.record.continues_document_id);
  const sealed = base.record.state === "sealed";

  // Only the fields the user changed are sent: an absent field is not modified.
  const initial = documentBody(valuesOf(base.record));
  const changes: components["schemas"]["DocumentPatch"] = Object.fromEntries(
    Object.entries(documentBody(values)).filter(
      ([name, value]) => initial[name as keyof typeof initial] !== value,
    ),
  );
  if (slug !== base.record.slug) changes.slug = slug;
  if (continues !== base.record.continues_document_id) changes.continues_document_id = continues;
  const changed = Object.keys(changes).length > 0;

  const save = useMutation({
    // No automatic retry: replaying after a lost answer would report a false conflict.
    retry: false,
    mutationFn: async () => {
      const { data, error, response } = await api.PATCH("/api/v1/documents/{document_id}", {
        params: { path: { document_id: base.record.id }, header: { "If-Match": base.etag } },
        body: changes,
      });
      if (data === undefined) {
        const { field, code } = firstFieldError(error);
        throw new PatchError(response.status, codeOf(error), field, code);
      }
      return { record: data, etag: response.headers.get("ETag") ?? "" };
    },
    onSuccess: async (saved) => {
      setBase(saved);
      setValues(valuesOf(saved.record));
      setSlug(saved.record.slug);
      setContinues(saved.record.continues_document_id);
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
      await queryClient.invalidateQueries({
        queryKey: ["document", activeOrganizationId, saved.record.id],
      });
    },
  });
  const conflict = save.error instanceof ApiError && save.error.code === "VERSION_CONFLICT";
  const message = save.error === null ? null : documentErrorKey(save.error);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // aria-disabled, not disabled: the focus stays on the button while sending.
    if (!changed || values.title.trim() === "" || save.isPending) return;
    save.mutate();
  };

  return (
    <form className="register-create" aria-labelledby={`${id}-title`} onSubmit={submit}>
      <h2 id={`${id}-title`}>{t("documents.edit.title")}</h2>
      {sealed && <p className="field-wide">{t("documents.edit.sealed")}</p>}
      <DocumentFields values={values} onChange={setValues} sealed={sealed} />
      {base.record.state === "in_construction" && (
        <p className="field field-wide">
          <label htmlFor={`${id}-slug`}>{t("documents.fields.slug")}</label>
          <input
            id={`${id}-slug`}
            value={slug}
            required
            pattern="[a-z0-9\-]{2,96}"
            maxLength={96}
            aria-describedby={`${id}-slug-hint`}
            onChange={(event) => setSlug(event.target.value)}
          />
          <span id={`${id}-slug-hint`} className="muted">
            {t("documents.edit.slugHint")}
          </span>
        </p>
      )}
      {/* The link of a sealed document is frozen (409 DOCUMENT_SEALED): not offered (E8.4). */}
      {!sealed && (
        <ContinuesField
          documentId={base.record.id}
          value={continues}
          current={base.record.continues}
          onChange={setContinues}
        />
      )}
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
          <Button
            type="submit"
            variant="primary"
            className="disabled:cursor-default disabled:opacity-50"
            aria-disabled={!changed || values.title.trim() === "" || save.isPending}
          >
            {t("documents.edit.save")}
          </Button>
        )}
      </p>
    </form>
  );
}
