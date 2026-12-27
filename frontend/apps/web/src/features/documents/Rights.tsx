// "Sensibilité et consentements" of a block (F7, H-11, INV-12): the sensitivity of the block
// (a write of the page, through `Blocks`) and its consents (their own endpoints). The name of
// the person concerned is read from `GET /consents`, which only the managers may call.
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, useIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import type { Confirmation } from "./ConfirmDialog";
import { documentErrorKey } from "./errors";
import {
  FileRefused,
  fileUpload,
  mediaTypeOf,
  PROOF_FILES,
  sha256Of,
  StillChecking,
  type UploadStep,
} from "./upload";
import { dateFormat } from "../../dateFormat";

type Block = components["schemas"]["BlockOut"];
type Sensitivity = Block["sensitivity"];
type ConsentIn = components["schemas"]["ConsentIn"];
type Listed = components["schemas"]["ConsentWithSubjectOut"];
type Summary = components["schemas"]["ConsentSummaryOut"];
export type SensitivityChange = Pick<
  components["schemas"]["BlockPatch"],
  "sensitivity" | "sacred_archive_requested"
>;

const SENSITIVITIES: Sensitivity[] = [
  "none",
  "personal_data",
  "identifiable_person",
  "community_knowledge",
  "restricted",
  "sacred",
];
const TYPES: ConsentIn["consent_type"][] = [
  "image_rights",
  "personal_data",
  "community_fpic",
  "author_rights",
  "other",
];
const SCOPES: ConsentIn["scope"][] = ["archive_and_publish", "archive_only", "educational_use"];
const CONSENT_ERRORS = [
  "CONSENT_PROOF_REQUIRED",
  "CONSENT_ALREADY_REVOKED",
  "FILE_NOT_CLEAN",
  "UNKNOWN_FILE",
];
const field = "my-3 grid gap-1";

export function Rights({
  block,
  number,
  editable,
  busy,
  confirm,
  onSensitivity,
  onChanged,
}: {
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  confirm: (request: Confirmation) => void;
  onSensitivity: (change: SensitivityChange, done: () => void) => void;
  /** Reads the page again: the summary of the consents of each block is the server's. */
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const id = useId();
  const valid = block.consents.filter((consent) => consent.valid).length;
  const summary = [
    t(`rights.sensitivities.${block.sensitivity}`),
    valid === 0 ? t("rights.noConsent") : t("rights.valid", { count: valid }),
  ].join(" · ");
  return (
    <div className="mt-2 border-0 border-t border-dotted border-rule">
      <button
        type="button"
        className="flex min-h-11 w-full items-center justify-between gap-3 border-0 bg-transparent px-0 text-left font-semibold"
        aria-expanded={open}
        aria-controls={`${id}-panel`}
        onClick={() => setOpen(!open)}
      >
        <span>
          {t("rights.title")}
          <span className="sr-only"> {t("qualify.ofBlock", { number })}</span>
        </span>
        <span className="text-sm font-normal text-muted">{open ? t("rights.close") : summary}</span>
      </button>
      <div id={`${id}-panel`} hidden={!open}>
        {open && (
          <Panel
            block={block}
            number={number}
            editable={editable}
            busy={busy}
            confirm={confirm}
            onSensitivity={onSensitivity}
            onChanged={onChanged}
          />
        )}
      </div>
    </div>
  );
}

function Panel({
  block,
  number,
  editable,
  busy,
  confirm,
  onSensitivity,
  onChanged,
}: {
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  confirm: (request: Confirmation) => void;
  onSensitivity: (change: SensitivityChange, done: () => void) => void;
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const [adding, setAdding] = useState(false);
  const [revokeError, setRevokeError] = useState<string | null>(null);
  // A live region that stays in the page: what it says is read when its text changes.
  const [notice, setNotice] = useState<string | null>(null);
  const adder = useRef<HTMLButtonElement>(null);
  const found = useQuery({
    queryKey: ["consents", activeOrganizationId, block.id],
    // A 403 or a 404 is an answer, not a failure to repeat: the names are for the managers.
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/consents", {
        params: { query: { block_id: block.id } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items;
    },
  });
  const refresh = async () => {
    await found.refetch();
    await onChanged();
  };

  const revoke = (consent: Listed) =>
    confirm({
      title: t("rights.revokeTitle", { who: consent.subject_label }),
      text: t("rights.revokeText"),
      action: t("rights.revokeConfirm"),
      onConfirm: () => {
        setRevokeError(null);
        setNotice(null);
        void (async () => {
          const { error, response } = await api.POST("/api/v1/consents/{consent_id}/revoke", {
            params: { path: { consent_id: consent.id } },
          });
          const failed = !response.ok;
          if (failed) {
            setRevokeError(errorKey(new ApiError(response.status, codeOf(error))));
          } else {
            setNotice("rights.consentRevoked");
          }
          await refresh();
          // The button that opened the dialog is gone with the consent that was valid.
          // After the dialog took its own focus back (it does so in a timeout of its own).
          if (!failed) setTimeout(() => adder.current?.focus(), 0);
        })();
      },
    });

  const items = found.data;
  return (
    <div className="mt-1 grid gap-2 border border-t-3 border-solid border-rule border-t-late bg-sheet px-4 pb-4">
      <h4 className="mb-0 mt-3 font-serif text-lg">{t("rights.panel", { number })}</h4>
      <SensitivityForm
        block={block}
        number={number}
        editable={editable}
        busy={busy}
        onSensitivity={onSensitivity}
      />
      <h5 className="m-0 mt-2 font-semibold">{t("rights.consents")}</h5>
      {found.isPending && <p role="status">{t("rights.loading")}</p>}
      {found.isError && items === undefined && (
        <>
          <p className="muted" role="note">
            {t("rights.namesHidden")}
          </p>
          <ConsentList
            label={t("rights.list", { number })}
            empty={t("rights.none")}
            items={block.consents.map((consent) => ({ ...consent, detail: null }))}
            onRevoke={null}
          />
        </>
      )}
      {items !== undefined && (
        <ConsentList
          label={t("rights.list", { number })}
          empty={t("rights.none")}
          items={items.map((consent) => ({ ...consent, detail: consent }))}
          onRevoke={editable ? revoke : null}
        />
      )}
      {revokeError !== null && <p role="alert">{t(revokeError)}</p>}
      <p role="status" className="register-ok m-0 empty:hidden">
        {notice === null ? null : t(notice)}
      </p>
      {editable && !adding && (
        <p className="m-0">
          <Button
            ref={adder}
            aria-expanded={false}
            onClick={() => {
              setNotice(null);
              setAdding(true);
            }}
          >
            {t("rights.add")}
          </Button>
        </p>
      )}
      {editable && adding && (
        <ConsentForm
          target={{ block_id: block.id }}
          label={t("rights.form", { number })}
          onDone={async () => {
            // The focus goes back at once: the list is read again behind it.
            setAdding(false);
            setNotice("rights.consentSaved");
            requestAnimationFrame(() => adder.current?.focus());
            await refresh();
          }}
          onCancel={() => {
            setAdding(false);
            requestAnimationFrame(() => adder.current?.focus());
          }}
        />
      )}
    </div>
  );
}

const errorKey = (error: unknown) => {
  const code = error instanceof ApiError ? error.code : null;
  if (code !== null && CONSENT_ERRORS.includes(code)) return `rights.errors.${code}`;
  if (error instanceof ApiError && error.status === 403) return "rights.errors.noRight";
  return documentErrorKey(error) ?? "documents.errors.generic";
};

function SensitivityForm({
  block,
  number,
  editable,
  busy,
  onSensitivity,
}: {
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  onSensitivity: (change: SensitivityChange, done: () => void) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [picked, setPicked] = useState<Sensitivity>(block.sensitivity);
  const [requested, setRequested] = useState(block.sacred_archive_requested);
  const [saved, setSaved] = useState(false);
  const sacred = picked === "sacred";
  const changed =
    picked !== block.sensitivity || (sacred && requested !== block.sacred_archive_requested);
  if (!editable) {
    return (
      <p>
        {t("rights.sensitivity")} : <b>{t(`rights.sensitivities.${block.sensitivity}`)}</b>
      </p>
    );
  }
  return (
    <form
      noValidate
      aria-label={t("rights.sensitivityForm", { number })}
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        if (busy || !changed) return;
        setSaved(false);
        onSensitivity({ sensitivity: picked, sacred_archive_requested: sacred && requested }, () =>
          setSaved(true),
        );
      }}
    >
      <p className={field}>
        <label htmlFor={`${id}-sensitivity`} className="text-sm text-muted">
          {t("rights.sensitivity")}
        </label>
        <select
          id={`${id}-sensitivity`}
          value={picked}
          aria-describedby={`${id}-help`}
          onChange={(event) => {
            setPicked(event.target.value as Sensitivity);
            setSaved(false);
          }}
        >
          {SENSITIVITIES.map((value) => (
            <option key={value} value={value}>
              {t(`rights.sensitivities.${value}`)}
            </option>
          ))}
        </select>
        <span id={`${id}-help`} className="text-sm text-muted">
          {t(`rights.help.${picked}`)}
        </span>
      </p>
      {sacred && (
        <>
          <label className="flex min-h-11 items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={requested}
              onChange={(event) => setRequested(event.target.checked)}
            />
            {t("rights.sacredRequested")}
          </label>
          <p className="register-note m-0" role="note">
            {t("rights.sacredNote")}
          </p>
        </>
      )}
      {saved && !changed && (
        <p role="status" className="register-ok">
          {t("rights.sensitivitySaved")}
        </p>
      )}
      <p className="m-0 mt-2">
        <Button type="submit" aria-disabled={busy || !changed}>
          {t("rights.saveSensitivity")}
        </Button>
      </p>
    </form>
  );
}

/** A consent as shown: `detail` (name, proof, dates) only for those who may read it. */
interface Row {
  id: string;
  consent_type: Summary["consent_type"];
  scope: Summary["scope"];
  valid: boolean;
  detail: Listed | null;
}

function ConsentList({
  label,
  empty,
  items,
  onRevoke,
}: {
  /** Accessible name of the list, and what it says when empty (a block, or the page). */
  label: string;
  empty: string;
  items: Row[];
  onRevoke: ((consent: Listed) => void) | null;
}) {
  const { t, i18n } = useTranslation();
  if (items.length === 0) return <p className="muted">{empty}</p>;
  const day = dateFormat(i18n.language, { dateStyle: "long" });
  return (
    <ul aria-label={label} className="m-0 list-none p-0">
      {items.map((consent) => {
        const { detail } = consent;
        const when = detail?.revoked_at
          ? t("rights.revokedOn", { date: day.format(new Date(detail.revoked_at)) })
          : detail?.given_at
            ? t("rights.givenOn", { date: day.format(new Date(detail.given_at)) })
            : null;
        return (
          <li
            key={consent.id}
            className="flex items-start gap-3 border-0 border-t border-dotted border-rule py-2"
          >
            <div className="min-w-0 flex-1">
              {detail !== null && <b className="block">{detail.subject_label}</b>}
              <span className="block text-sm text-muted">
                {t(`rights.types.${consent.consent_type}`)} · {t(`rights.scopes.${consent.scope}`)}
              </span>
              <span className="block text-sm text-muted">
                {[detail?.proof_file_id ? t("rights.proof") : null, when]
                  .filter(Boolean)
                  .join(" · ")}
                {when !== null || detail?.proof_file_id ? " · " : ""}
                <b className={consent.valid ? "text-ok" : "text-late"}>
                  {consent.valid ? t("rights.validNow") : t("rights.invalid")}
                </b>
              </span>
            </div>
            {onRevoke !== null && consent.valid && detail !== null && (
              <Button
                variant="link"
                aria-label={t("rights.revokeOf", { who: detail.subject_label })}
                onClick={() => onRevoke(detail)}
              >
                {t("rights.revoke")}
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function ConsentForm({
  target,
  label: formLabel,
  onDone,
  onCancel,
}: {
  /** A consent is on one block, or on the page itself. */
  target: { block_id: string } | { page_id: string };
  label: string;
  onDone: () => Promise<void>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const { api } = useSession();
  const id = useId();
  const intent = useIdempotencyKey();
  const [kind, setKind] = useState<ConsentIn["subject_kind"]>("person");
  const [name, setName] = useState("");
  const [type, setType] = useState<ConsentIn["consent_type"]>("image_rights");
  const [scope, setScope] = useState<ConsentIn["scope"]>("archive_and_publish");
  const [file, setFile] = useState<File | null>(null);
  const [given, setGiven] = useState("");
  const [expires, setExpires] = useState("");
  const [label, setLabel] = useState("");
  const [tried, setTried] = useState(false);
  const [step, setStep] = useState<UploadStep | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [working, setWorking] = useState(false);
  const task = useRef<ReturnType<typeof fileUpload> | null>(null);
  const abort = useRef<AbortController | null>(null);
  const first = useRef<HTMLInputElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const proofInput = useRef<HTMLInputElement>(null);
  useEffect(() => first.current?.focus(), []);
  useEffect(() => () => abort.current?.abort(), []);

  const needsProof = type === "community_fpic";
  const missing = { name: name.trim() === "", proof: needsProof && file === null };
  /** Another request is another intent: it must not reuse the key of the previous one. */
  const edit =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      set(value);
      intent.renew();
      setFailure(null);
    };
  const pickFile = (next: File | null) => {
    // Another file is another upload: the one in progress is not resumed.
    task.current = null;
    setStep(null);
    edit(setFile)(next);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setTried(true);
    if (working) return;
    if (missing.name || missing.proof) {
      (missing.name ? nameInput : proofInput).current?.focus();
      return;
    }
    const controller = new AbortController();
    abort.current = controller;
    setWorking(true);
    setFailure(null);
    try {
      let proof: string | null = null;
      if (file !== null) {
        task.current ??= fileUpload({
          api,
          file,
          mediaType: mediaTypeOf(file),
          hash: sha256Of,
          purpose: "consent_proof",
        });
        proof = (await task.current.run(setStep, controller.signal)).fileId;
      }
      const { error, response } = await api.POST("/api/v1/consents", {
        params: { header: { [IDEMPOTENCY_HEADER]: intent.key } },
        body: {
          ...target,
          subject_kind: kind,
          subject_label: name.trim(),
          consent_type: type,
          scope,
          proof_file_id: proof,
          given_at: given || null,
          expires_at: expires || null,
          local_contexts_label: label.trim() || null,
        },
      });
      if (!response.ok) {
        const fields = (error as { errors?: { code: string }[] } | undefined)?.errors ?? [];
        const field = fields.find(({ code }) => CONSENT_ERRORS.includes(code));
        throw new ApiError(response.status, field?.code ?? codeOf(error));
      }
      if (!controller.signal.aborted) await onDone();
    } catch (error) {
      if (!controller.signal.aborted) setFailure(error);
    } finally {
      if (!controller.signal.aborted) setWorking(false);
    }
  };

  const refused = failure instanceof FileRefused;
  const message =
    failure === null
      ? null
      : refused
        ? `blocks.files.refused.${failure.state}`
        : failure instanceof StillChecking
          ? "blocks.files.slow"
          : failure instanceof ApiError
            ? errorKey(failure)
            : "blocks.files.interrupted";
  const problem = (key: string, show: boolean, text: string) =>
    tried && show ? (
      <span id={`${id}-${key}-error`} className="text-sm text-late">
        {t(text)}
      </span>
    ) : null;
  const invalid = (key: string, show: boolean) =>
    tried && show ? { "aria-invalid": true, "aria-describedby": `${id}-${key}-error` } : {};

  return (
    <form
      noValidate
      aria-label={formLabel}
      onSubmit={(event) => void submit(event)}
      className="mt-2 border border-t-3 border-solid border-rule border-t-late bg-sheet px-4 pb-4"
    >
      <h5 className="mb-0 mt-3 font-semibold">{t("rights.add")}</h5>
      <fieldset>
        <legend className="text-sm text-muted">{t("rights.subject")}</legend>
        {(["person", "community"] as const).map((value, index) => (
          <label key={value} className="mr-6 inline-flex min-h-11 items-center gap-2">
            <input
              ref={index === 0 ? first : undefined}
              type="radio"
              name={`${id}-kind`}
              checked={kind === value}
              onChange={() => {
                edit(setKind)(value);
                setType(value === "community" ? "community_fpic" : "image_rights");
              }}
            />
            {t(`rights.kinds.${value}`)}
          </label>
        ))}
      </fieldset>
      <p className={field}>
        <label htmlFor={`${id}-name`} className="text-sm text-muted">
          {t("rights.name")}
        </label>
        <input
          ref={nameInput}
          id={`${id}-name`}
          value={name}
          maxLength={500}
          autoComplete="off"
          {...invalid("name", missing.name)}
          onChange={(event) => edit(setName)(event.target.value)}
        />
        {problem("name", missing.name, "rights.nameMissing")}
      </p>
      <div className="grid gap-x-3 sm:grid-cols-2">
        <p className={field}>
          <label htmlFor={`${id}-type`} className="text-sm text-muted">
            {t("rights.type")}
          </label>
          <select
            id={`${id}-type`}
            value={type}
            onChange={(event) => edit(setType)(event.target.value as ConsentIn["consent_type"])}
          >
            {TYPES.map((value) => (
              <option key={value} value={value}>
                {t(`rights.types.${value}`)}
              </option>
            ))}
          </select>
        </p>
        <p className={field}>
          <label htmlFor={`${id}-scope`} className="text-sm text-muted">
            {t("rights.scope")}
          </label>
          <select
            id={`${id}-scope`}
            value={scope}
            onChange={(event) => edit(setScope)(event.target.value as ConsentIn["scope"])}
          >
            {SCOPES.map((value) => (
              <option key={value} value={value}>
                {t(`rights.scopes.${value}`)}
              </option>
            ))}
          </select>
        </p>
      </div>
      <p className={field}>
        <label htmlFor={`${id}-proof`} className="text-sm text-muted">
          {needsProof ? t("rights.proofRequired") : t("rights.proofOptional")}
        </label>
        <input
          ref={proofInput}
          id={`${id}-proof`}
          type="file"
          accept={PROOF_FILES}
          aria-describedby={`${id}-proof-hint`}
          {...invalid("proof", missing.proof)}
          onChange={(event) => pickFile(event.target.files?.[0] ?? null)}
        />
        <span id={`${id}-proof-hint`} className="text-sm text-muted">
          {t("rights.proofHint")}
        </span>
        {problem("proof", missing.proof, "rights.proofMissing")}
      </p>
      <div className="grid gap-x-3 sm:grid-cols-2">
        <p className={field}>
          <label htmlFor={`${id}-given`} className="text-sm text-muted">
            {t("rights.given")}
          </label>
          <input
            id={`${id}-given`}
            type="date"
            value={given}
            onChange={(event) => edit(setGiven)(event.target.value)}
          />
        </p>
        <p className={field}>
          <label htmlFor={`${id}-expires`} className="text-sm text-muted">
            {t("rights.expires")}
          </label>
          <input
            id={`${id}-expires`}
            type="date"
            value={expires}
            onChange={(event) => edit(setExpires)(event.target.value)}
          />
        </p>
      </div>
      {kind === "community" && (
        <p className={field}>
          <label htmlFor={`${id}-label`} className="text-sm text-muted">
            {t("rights.label")}
          </label>
          <input
            id={`${id}-label`}
            value={label}
            maxLength={200}
            placeholder={t("rights.labelHint")}
            onChange={(event) => edit(setLabel)(event.target.value)}
          />
        </p>
      )}
      {working && step !== null && failure === null && (
        <>
          <p role="status">
            {step.phase === "sending"
              ? t("rights.sending", { percent: Math.round((step.done / step.total) * 100) })
              : t(`blocks.files.${step.phase}`)}
          </p>
          <progress
            aria-label={t("blocks.files.progress")}
            {...(step.phase === "checking" ? {} : { value: step.done, max: step.total })}
          />
        </>
      )}
      {message !== null && <p role="alert">{t(message)}</p>}
      <p className="m-0 mt-2 flex flex-wrap gap-2">
        <Button type="submit" variant="primary" aria-disabled={working}>
          {t("rights.submit")}
        </Button>
        <Button onClick={onCancel}>{t("rights.cancel")}</Button>
      </p>
    </form>
  );
}

/**
 * Consents of the page itself (not of one of its blocks): the same list, form and revocation
 * as a block, on `page_id`. Only those given for the page are listed here; the blocks keep theirs.
 */
export function PageConsents({
  pageId,
  editable,
  confirm,
  onChanged,
}: {
  pageId: string;
  editable: boolean;
  confirm: (request: Confirmation) => void;
  /** A consent changes the `ETag` of the page: it is read again, or the next write answers 412. */
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [revokeError, setRevokeError] = useState<string | null>(null);
  const adder = useRef<HTMLButtonElement>(null);
  const found = useQuery({
    queryKey: ["consents", activeOrganizationId, "page", pageId],
    enabled: open,
    // A 403 or a 404 is an answer: the names are for the managers.
    retry: false,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/consents", {
        params: { query: { page_id: pageId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items.filter((consent) => consent.block_id === null);
    },
  });
  const revoke = (consent: Listed) =>
    confirm({
      title: t("rights.revokeTitle", { who: consent.subject_label }),
      text: t("rights.revokeText"),
      action: t("rights.revokeConfirm"),
      onConfirm: () => {
        setRevokeError(null);
        setNotice(null);
        void (async () => {
          const { error, response } = await api.POST("/api/v1/consents/{consent_id}/revoke", {
            params: { path: { consent_id: consent.id } },
          });
          const failed = !response.ok;
          if (failed) setRevokeError(errorKey(new ApiError(response.status, codeOf(error))));
          else setNotice("rights.consentRevoked");
          await found.refetch();
          await onChanged();
          // The button that opened the dialog is gone with the consent that was valid.
          if (!failed) setTimeout(() => adder.current?.focus(), 0);
        })();
      },
    });
  const items = found.data;
  const valid = items?.filter((consent) => consent.valid).length;
  return (
    <div className="register-part-rights">
      <button
        type="button"
        className="flex min-h-11 w-full items-center justify-between gap-3 border-0 bg-transparent px-0 text-left font-semibold"
        aria-expanded={open}
        aria-controls={`${id}-panel`}
        onClick={() => setOpen(!open)}
      >
        <span>{t("rights.pageTitle")}</span>
        <span className="text-sm font-normal text-muted">
          {open
            ? t("rights.close")
            : valid === undefined
              ? ""
              : valid === 0
                ? t("rights.noConsent")
                : t("rights.valid", { count: valid })}
        </span>
      </button>
      <div id={`${id}-panel`} hidden={!open}>
        {open && (
          <div className="grid gap-2 border border-t-3 border-solid border-rule border-t-late bg-sheet px-4 pb-4">
            <p className="muted mb-0 mt-3">{t("rights.pageIntro")}</p>
            {found.isPending && <p role="status">{t("rights.loading")}</p>}
            {found.isError && items === undefined && (
              <p className="muted" role="note">
                {t("rights.namesHidden")}
              </p>
            )}
            {items !== undefined && (
              <ConsentList
                label={t("rights.pageList")}
                empty={t("rights.pageNone")}
                items={items.map((consent) => ({ ...consent, detail: consent }))}
                onRevoke={editable ? revoke : null}
              />
            )}
            {revokeError !== null && <p role="alert">{t(revokeError)}</p>}
            <p role="status" className="register-ok m-0 empty:hidden">
              {notice === null ? null : t(notice)}
            </p>
            {editable && !adding && (
              <p className="m-0">
                <Button
                  ref={adder}
                  aria-expanded={false}
                  onClick={() => {
                    setNotice(null);
                    setAdding(true);
                  }}
                >
                  {t("rights.add")}
                </Button>
              </p>
            )}
            {editable && adding && (
              <ConsentForm
                target={{ page_id: pageId }}
                label={t("rights.pageForm")}
                onDone={async () => {
                  setAdding(false);
                  setNotice("rights.consentSaved");
                  requestAnimationFrame(() => adder.current?.focus());
                  await found.refetch();
                  await onChanged();
                }}
                onCancel={() => {
                  setAdding(false);
                  requestAnimationFrame(() => adder.current?.focus());
                }}
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
