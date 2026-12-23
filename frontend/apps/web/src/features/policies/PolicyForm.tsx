// Change of one check rule, opened under its row or in its card: the thresholds it reads (in %)
// and, when the organization may, the box "Règle active". The entry lives here: typing draws
// this form only, not the list (front-perf 17). Checked on "Enregistrer" (or Entrée); refusals
// are said under the field or in the form, never in the server's words. Once saved, the form
// stays open, set to the answer, with « Fermer » (QA 19: no shift of the page).
import { Button } from "@kimoko/ui";
import {
  type FormEvent,
  type MutableRefObject,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";

import {
  bodyOf,
  canToggle,
  draftOf,
  EDITABLE_PARAMETERS,
  invalidParameter,
  isChanged,
  isLowThreshold,
  type Policy,
  type PolicyBody,
  type PolicyDraft,
  recalibrate,
} from "./policies";

export interface FieldError {
  field: string;
  key: string;
}

/** Asked by the screen: set the whole form to the rule (saved), or the box only (409). */
export interface FormSync {
  mode: "all" | "active";
}

/** The entry, kept by the screen so that it survives a switch between table and cards. */
export interface Held {
  base: Policy;
  sync: FormSync | null;
  initial: PolicyDraft;
  draft: PolicyDraft;
}

export function PolicyForm({
  id,
  policy,
  rule,
  pending,
  online,
  offlineId,
  fieldError,
  alert,
  alertRef,
  saved,
  sync,
  firstRef,
  closeRef,
  fieldRefs,
  keep,
  onEdit,
  onSave,
  onCancel,
}: {
  id: string;
  /** The rule as last read: the form follows it (QA 1). */
  policy: Policy;
  rule: string;
  pending: boolean;
  online: boolean;
  offlineId: string;
  /** A refusal of a threshold by the server, or null. */
  fieldError: FieldError | null;
  /** A refusal said in the form, and whether it may be tried again; or null. */
  alert: { key: string; retry: boolean } | null;
  alertRef: RefObject<HTMLDivElement>;
  /** Version just saved, while nothing was typed since; or null. */
  saved: number | null;
  sync: FormSync | null;
  /** The first control: the screen focuses it when the form really opens (QA 9). */
  firstRef: MutableRefObject<HTMLInputElement | null>;
  closeRef: MutableRefObject<HTMLButtonElement | null>;
  /** The inputs of the thresholds, by parameter: a refusal about one focuses it. */
  fieldRefs: RefObject<Map<string, HTMLInputElement>>;
  /** Written at each change, read when the form mounts again (QA 9); never drawn. */
  keep: MutableRefObject<Held | null>;
  /** Stable: something was typed (another body, so another key). */
  onEdit: () => void;
  onSave: (body: PolicyBody) => void;
  onCancel: () => void;
}) {
  const { t, i18n } = useTranslation();
  const uid = useId();
  const saveRef = useRef<HTMLButtonElement>(null);
  const language = i18n.language;
  const [held, setHeld] = useState<Held>(() => {
    if (keep.current?.base.code === policy.code) return keep.current;
    const start = draftOf(policy, language);
    return { base: policy, sync, initial: start, draft: start };
  });
  const [localError, setLocalError] = useState<string | null>(null);

  // Follow the rule read again, then what the screen asks (adjusted while drawing, no effect).
  let next = held;
  if (next.base !== policy) {
    next = {
      ...next,
      base: policy,
      ...recalibrate(next.base, next.initial, next.draft, policy, language),
    };
  }
  if (next.sync !== sync) {
    if (sync?.mode === "all") {
      const start = draftOf(policy, language);
      next = { ...next, initial: start, draft: start };
    } else if (sync?.mode === "active") {
      next = { ...next, draft: { ...next.draft, active: policy.is_active } };
    }
    next = { ...next, sync };
  }
  if (next !== held) setHeld(next);
  useEffect(() => {
    keep.current = held;
  }, [keep, held]);
  const { initial, draft } = next;

  const keys = EDITABLE_PARAMETERS[policy.code] ?? [];
  const toggle = canToggle(policy);
  const changed = isChanged(policy, initial, draft);
  const noChangeId = `${uid}-nochange`;
  const blocked = !changed || !online || pending;

  const edit = (changes: Partial<PolicyDraft>) => {
    setHeld((now) => ({ ...now, draft: { ...now.draft, ...changes } }));
    setLocalError(null);
    onEdit();
  };
  const submit = () => {
    if (blocked) return;
    const invalid = invalidParameter(policy, initial, draft);
    if (invalid !== null) {
      setLocalError(invalid);
      fieldRefs.current?.get(invalid)?.focus();
      return;
    }
    onSave(bodyOf(policy, initial, draft));
  };
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    submit();
  };
  const live = pending
    ? t("policies.form.saving")
    : saved !== null
      ? t("policies.saved", { rule, version: saved })
      : "";
  const closing = saved !== null && !changed;

  return (
    <form id={id} noValidate onSubmit={onSubmit}>
      <fieldset className="pol-form">
        <legend>{t("policies.form.legend", { rule })}</legend>
        {keys.map((key, index) => {
          const error =
            localError === key
              ? "policies.errors.range"
              : fieldError?.field === key
                ? fieldError.key
                : null;
          const inputId = `${uid}-${key}`;
          const text = draft.texts[key] ?? "";
          const low = isLowThreshold(text);
          const described = [
            `${inputId}-help`,
            low && `${inputId}-low`,
            error !== null && `${inputId}-error`,
          ]
            .filter(Boolean)
            .join(" ");
          return (
            <p key={key} className={error === null ? "pub-field" : "pub-field pub-field-error"}>
              <label htmlFor={inputId}>{t(`policies.params.${key}.label`)}</label>
              <span className="pol-pct">
                <input
                  id={inputId}
                  ref={(element) => {
                    if (index === 0) firstRef.current = element;
                    if (element === null) fieldRefs.current?.delete(key);
                    else fieldRefs.current?.set(key, element);
                  }}
                  type="text"
                  inputMode="decimal"
                  autoComplete="off"
                  value={text}
                  readOnly={pending}
                  aria-invalid={error !== null}
                  aria-describedby={described}
                  onChange={(event) =>
                    edit({ texts: { ...draft.texts, [key]: event.target.value } })
                  }
                />
                <span aria-hidden="true">%</span>
              </span>
              <span id={`${inputId}-help`} className="muted block">
                {t(`policies.params.${key}.help`)}
              </span>
              {low && (
                <span id={`${inputId}-low`} className="pub-note pub-note-warn block">
                  {t("policies.form.lowThreshold")}
                </span>
              )}
              {error !== null && (
                <span id={`${inputId}-error`} className="pub-error block">
                  {t(error)}
                </span>
              )}
            </p>
          );
        })}
        {toggle ? (
          // Not `.pub-field`: its inputs take the whole width.
          <p>
            <label>
              <input
                ref={(element) => {
                  if (keys.length === 0) firstRef.current = element;
                }}
                type="checkbox"
                checked={draft.active}
                aria-describedby={`${uid}-active-help`}
                onChange={(event) => {
                  if (!pending) edit({ active: event.target.checked });
                }}
              />{" "}
              {t("policies.form.active")}
            </label>
            <span id={`${uid}-active-help`} className="muted block">
              {t("policies.form.activeHelp")}
            </span>
          </p>
        ) : (
          policy.severity === "blocking" && (
            <p className="muted">{t("policies.form.alwaysActive")}</p>
          )
        )}
        {alert !== null && (
          <div role="alert" tabIndex={-1} ref={alertRef} className="pub-alert">
            <p>{t(alert.key)}</p>
            {alert.retry && (
              <Button
                aria-disabled={!online || pending}
                aria-describedby={online ? undefined : offlineId}
                onClick={() => {
                  if (!online || pending) return;
                  // The alert goes away with the attempt: the focus goes first (QA 5).
                  saveRef.current?.focus();
                  submit();
                }}
              >
                {t("session.retry")}
              </Button>
            )}
          </div>
        )}
        <p role="status" className="pub-live">
          {live}
        </p>
        <p className="pub-actions">
          <Button
            ref={saveRef}
            type="submit"
            variant="primary"
            aria-disabled={blocked}
            aria-describedby={
              [!changed && noChangeId, !online && offlineId].filter(Boolean).join(" ") || undefined
            }
          >
            {t("policies.form.save")}
          </Button>
          {/* Never held while sending (QA 6): closing leaves a late answer to the list only. */}
          <Button ref={closing ? closeRef : undefined} variant="quiet" onClick={onCancel}>
            {closing ? t("policies.form.close") : t("policies.form.cancel")}
          </Button>
        </p>
        {!changed && (
          <span id={noChangeId} className="sr-only">
            {t("policies.form.noChange")}
          </span>
        )}
      </fieldset>
    </form>
  );
}
