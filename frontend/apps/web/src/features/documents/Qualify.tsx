// "Qualifier un bloc" (F6, R19, H-01, H-35): change the status of a block or ask for its
// examination, always with a written reason, and read the history of the changes. The badges
// stay `<ContentBadges>`. Nothing is guessed here: the block is read again after each write.
import type { components } from "@kimoko/api-private";
import { Button, ContentBadges } from "@kimoko/ui";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { useIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import type { Confirmation } from "./ConfirmDialog";
import { documentErrorKey } from "./errors";
import { dateFormat } from "../../dateFormat";

type Block = components["schemas"]["BlockOut"];
export type TrustChange = components["schemas"]["TrustChangeIn"];
type Status = Block["trust"]["status"];

const STATUSES: Status[] = [
  "documented_fact",
  "interpretation",
  "hypothesis",
  "emerging_idea",
  "experimental_result",
];
// H-35: a block that is no longer "proposed" changes status only through an archivist.
const INITIAL_LEVEL = "proposed";

const ERRORS: Record<string, string> = {
  VALIDATION_TRANSITION_FORBIDDEN: "qualify.errors.forbidden",
  AI_CANNOT_VALIDATE: "qualify.errors.ai",
  DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE: "qualify.errors.needsArchived",
  UNCHANGED: "qualify.errors.unchanged",
};

export function Qualify({
  block,
  number,
  editable,
  busy,
  confirm,
  onQualify,
}: {
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  confirm: (request: Confirmation) => void;
  onQualify: (body: TrustChange, key: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const { trust } = block;
  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-3">
        <ContentBadges
          status={trust.status}
          origin={trust.origin}
          validation={trust.validation_level}
        />
        {editable && (
          <Button
            ref={opener}
            variant="link"
            className="ml-auto"
            aria-expanded={open}
            aria-label={t("qualify.open", { number })}
            onClick={() => {
              setSaved(false);
              setOpen(!open);
            }}
          >
            {t("qualify.action")}
          </Button>
        )}
      </div>
      {saved && !open && (
        <p role="status" className="register-ok">
          {t("qualify.saved")}
        </p>
      )}
      {editable && open && (
        <QualifyForm
          block={block}
          number={number}
          busy={busy}
          confirm={confirm}
          onQualify={onQualify}
          onClose={close}
          onSaved={() => {
            setSaved(true);
            close();
          }}
        />
      )}
      <History block={block} number={number} />
    </div>
  );
}

function QualifyForm({
  block,
  number,
  busy,
  confirm,
  onQualify,
  onClose,
  onSaved,
}: {
  block: Block;
  number: number;
  busy: boolean;
  confirm: (request: Confirmation) => void;
  onQualify: (body: TrustChange, key: string) => Promise<void>;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const intent = useIdempotencyKey();
  const { status, validation_level: level } = block.trust;
  const locked = level !== INITIAL_LEVEL;
  const [picked, setPicked] = useState<Status>(status);
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const reasonInput = useRef<HTMLTextAreaElement>(null);
  const firstRadio = useRef<HTMLInputElement>(null);
  const closer = useRef<HTMLButtonElement>(null);
  useEffect(() => (locked ? closer.current : firstRadio.current)?.focus(), [locked]);

  const missing = reason.trim() === "";
  const same = picked === status;
  const send = (body: TrustChange) => {
    setRefusal(null);
    onQualify(body, intent.key).then(
      () => {
        intent.renew();
        onSaved();
      },
      (error: unknown) => {
        setRefusal(error instanceof ApiError ? (error.code ?? "generic") : "generic");
      },
    );
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTried(true);
    if (busy) return;
    if (missing) return reasonInput.current?.focus();
    if (same) return firstRadio.current?.focus();
    send({ status: picked, reason: reason.trim() });
  };
  const exam = () => {
    setTried(true);
    if (busy) return;
    if (missing) return reasonInput.current?.focus();
    confirm({
      title: t("qualify.examTitle", { number }),
      text: t("qualify.examText"),
      action: t("qualify.examConfirm"),
      onConfirm: () => send({ validation_level: "under_review", reason: reason.trim() }),
    });
  };
  const edit =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      set(value);
      intent.renew();
      setRefusal(null);
    };
  // The block is read again after a refusal: the message follows what it is now (H-35).
  const message =
    refusal === null
      ? null
      : refusal === "FORBIDDEN_ACTION"
        ? locked
          ? "qualify.errors.locked"
          : "qualify.errors.noRight"
        : (ERRORS[refusal] ?? documentErrorKey(new ApiError(0, refusal)));

  return (
    <form
      noValidate
      aria-label={t("qualify.form", { number })}
      onSubmit={submit}
      className="mt-3 grid gap-3 border border-t-3 border-solid border-rule border-t-late bg-sheet px-4 pb-4"
    >
      <h4 className="mb-0 mt-3 font-serif text-lg">{t("qualify.title", { number })}</h4>
      {locked ? (
        <p className="register-note m-0" role="note">
          {t("qualify.locked", { level: t(`trust.levels.${level}`) })}
        </p>
      ) : (
        <>
          <fieldset className="m-0 border-0 p-0">
            <legend className="text-sm text-muted">{t("qualify.status")}</legend>
            {STATUSES.map((value, index) => (
              <label key={value} className="flex min-h-11 items-center gap-2">
                <input
                  ref={index === 0 ? firstRadio : undefined}
                  type="radio"
                  name={`${id}-status`}
                  checked={picked === value}
                  aria-describedby={tried && same ? `${id}-same` : undefined}
                  onChange={() => edit(setPicked)(value)}
                />
                {t(`trust.statuses.${value}`)}
              </label>
            ))}
            {tried && same && !missing && (
              <span id={`${id}-same`} className="text-sm text-late">
                {t("qualify.errors.unchanged")}
              </span>
            )}
          </fieldset>
          <p className="grid gap-1">
            <label htmlFor={`${id}-reason`} className="text-sm text-muted">
              {t("qualify.reason")}
            </label>
            <textarea
              ref={reasonInput}
              id={`${id}-reason`}
              rows={3}
              maxLength={2000}
              value={reason}
              placeholder={t("qualify.reasonHint")}
              aria-invalid={tried && missing ? true : undefined}
              aria-describedby={`${id}-reason-help`}
              onChange={(event) => edit(setReason)(event.target.value)}
            />
            <span
              id={`${id}-reason-help`}
              className={tried && missing ? "text-sm text-late" : "text-sm text-muted"}
            >
              {tried && missing ? t("qualify.reasonMissing") : t("qualify.reasonKept")}
            </span>
          </p>
        </>
      )}
      {message !== null && <p role="alert">{t(message)}</p>}
      <p className="m-0 flex flex-wrap gap-2">
        {!locked && (
          <>
            <Button type="submit" variant="primary" aria-disabled={busy}>
              {t("qualify.submit")}
            </Button>
            <Button aria-disabled={busy} onClick={exam}>
              {t("qualify.exam")}
            </Button>
          </>
        )}
        <Button ref={closer} onClick={onClose}>
          {t("qualify.close")}
        </Button>
      </p>
    </form>
  );
}

function History({ block, number }: { block: Block; number: number }) {
  const { t, i18n } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const id = useId();
  const [open, setOpen] = useState(false);
  const { trust } = block;
  const found = useQuery({
    // The block read again (new status or level) is a new history to read.
    queryKey: [
      "trust-history",
      activeOrganizationId,
      block.id,
      trust.status,
      trust.validation_level,
    ],
    enabled: open,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/blocks/{block_id}/trust-history", {
        params: { path: { block_id: block.id } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return [...data.items].sort((a, b) => b.changed_at.localeCompare(a.changed_at));
    },
  });
  const value = (field: string, raw: string | null) => {
    if (raw === null) return "—";
    const group = { status: "statuses", validation_level: "levels", origin: "origins" }[field];
    const key = `trust.${group}.${raw}`;
    return i18n.exists(key) ? t(key) : raw;
  };
  const fieldName = (field: string) =>
    t(`trust.${field === "validation_level" ? "validation" : field}`);
  const date = dateFormat(i18n.language, { dateStyle: "medium", timeStyle: "short" });
  return (
    <div className="mt-2 border-0 border-t border-dotted border-rule">
      <button
        type="button"
        className="flex min-h-11 w-full items-center justify-between gap-3 border-0 bg-transparent px-0 text-left font-semibold"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        onClick={() => setOpen(!open)}
      >
        <span>
          {t("qualify.historyTitle")}
          <span className="sr-only"> {t("qualify.ofBlock", { number })}</span>
        </span>
        {found.data !== undefined && (
          <span className="text-sm font-normal text-muted">
            {t("qualify.changes", { count: found.data.length })}
          </span>
        )}
      </button>
      <div id={`${id}-list`} hidden={!open}>
        {open && found.isPending && <p role="status">{t("qualify.loading")}</p>}
        {open && found.isError && (
          <p role="alert">
            {t("qualify.historyFailed")}{" "}
            <Button onClick={() => void found.refetch()}>{t("sources.retry")}</Button>
          </p>
        )}
        {found.data?.length === 0 && <p className="muted">{t("qualify.noChange")}</p>}
        {found.data !== undefined && found.data.length > 0 && (
          <ol aria-label={t("qualify.historyOf", { number })} className="m-0 list-none p-0">
            {found.data.map((change) => (
              <li key={change.id} className="border-0 border-t border-dotted border-rule py-2">
                <b>
                  {t("qualify.change", {
                    field: fieldName(change.field),
                    from: value(change.field, change.old_value),
                    to: value(change.field, change.new_value),
                  })}
                </b>
                <span className="block text-sm text-muted">
                  {t("qualify.by", {
                    date: date.format(new Date(change.changed_at)),
                    who: change.changed_by.slice(-8),
                  })}
                </span>
                <q className="font-serif">
                  {change.reason === "content_changed" || change.reason === "source_removed"
                    ? t(`qualify.reasons.${change.reason}`)
                    : change.reason}
                </q>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}
