// "Règles de contrôle de publication" (E10.5c): the check rules of the active organization, a
// threshold to set, a non-blocking rule to switch off. The API decides (right, second factor,
// what may be weakened); the screen words its answers and never shows a code nor the server's
// `name`. One change at a time; never sent without the network, never replayed. The entry lives
// in the form: typing does not draw the list again (front-perf 17).
import { Button } from "@kimoko/ui";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import { useOnline } from "../imports/useOnline";
import { SEVERITIES } from "../publication/checks";
import { useMediaQuery } from "../publication/useMediaQuery";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { policiesReadErrorKey, policyErrorKey } from "./errors";
import { useSavePolicy } from "./mutations";
import { PoliciesCards } from "./PoliciesCards";
import { type FamilyView, PoliciesTable, type RuleView } from "./PoliciesTable";
import {
  EDITABLE_PARAMETERS,
  formatPercent,
  groupRules,
  isEditable,
  type PolicyBody,
  ruleNameKey,
  stateOf,
} from "./policies";
import { type FieldError, type FormSync, type Held, PolicyForm } from "./PolicyForm";
import { usePolicies } from "./queries";

/** Same threshold as the narrow layout of styles.css (`max-width: 40rem`). */
const WIDE = "(min-width: 40.0625rem)";

export function PoliciesScreen({ onBack }: { onBack: () => void }) {
  const { t, i18n } = useTranslation();
  const id = useId();
  const { activeOrganizationId } = useSession();
  const online = useOnline();
  const wide = useMediaQuery(WIDE, true);
  const policies = usePolicies();
  const { save, renew } = useSavePolicy();
  /** Code of the rule being changed, or null. */
  const [editing, setEditing] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [sync, setSync] = useState<FormSync | null>(null);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [formAlert, setFormAlert] = useState<{ key: string; retry: boolean } | null>(null);
  const [screenAlert, setScreenAlert] = useState<string | null>(null);
  const sending = useRef(false);
  /** Each opening of a form: a late answer to an earlier one says nothing (QA 6). */
  const opening = useRef(0);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const fieldRefs = useRef(new Map<string, HTMLInputElement>());
  const firstRef = useRef<HTMLInputElement | null>(null);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const keep = useRef<Held | null>(null);
  const formAlertRef = useRef<HTMLDivElement>(null);
  const screenAlertRef = useRef<HTMLDivElement>(null);
  /** What takes the focus once the next render is drawn. */
  const focusNext = useRef<(() => HTMLElement | null | undefined) | null>(null);
  useEffect(() => {
    const target = focusNext.current;
    if (target === null) return;
    focusNext.current = null;
    target()?.focus();
  });

  const items = policies.data?.items;
  const language = i18n.language;
  const families = useMemo((): FamilyView[] => {
    if (items === undefined) return [];
    return groupRules(items).map(({ family, policies: list }) => ({
      family,
      label: t(`policies.family.${family}`),
      rules: list.map((policy): RuleView => {
        const severity = (SEVERITIES as readonly string[]).includes(policy.severity)
          ? policy.severity
          : "unknown";
        const keys = EDITABLE_PARAMETERS[policy.code];
        const percent =
          keys?.[0] === undefined ? null : formatPercent(policy.parameters[keys[0]], language);
        return {
          policy,
          name: t(ruleNameKey(policy.code)),
          rejects: policy.rejects_definitively,
          severity: t(`publication.checks.severity.${severity}`),
          state: t(`policies.state.${stateOf(policy)}`),
          origin:
            policy.source === "organization"
              ? t("policies.origin.organization", { version: policy.version })
              : t("policies.origin.global"),
          threshold:
            keys === undefined
              ? t("policies.threshold.none")
              : percent === null
                ? t("policies.threshold.default")
                : t("policies.threshold.value", { value: percent }),
        };
      }),
    }));
  }, [items, t, language]);

  // A rule gone from a list read again (other than by a 404): nothing left to change (QA 10).
  const gone = editing !== null && items !== undefined && !items.some((p) => p.code === editing);
  useEffect(() => {
    if (gone) setEditing(null);
  }, [gone]);

  const offlineId = `${id}-offline`;
  const busyId = `${id}-busy`;
  const formId = `${id}-form`;
  const pending = save.isPending;

  const close = (code: string) => {
    if (save.isPending) {
      // The answer will only set the list (mutation-level callbacks); no message, no focus.
      save.reset();
      sending.current = false;
      renew();
    }
    opening.current += 1;
    keep.current = null;
    setEditing(null);
    setSaved(null);
    setFieldError(null);
    setFormAlert(null);
    focusNext.current = () => buttons.current.get(code);
  };
  const open = (code: string) => {
    renew();
    save.reset();
    opening.current += 1;
    keep.current = null;
    setFieldError(null);
    setFormAlert(null);
    setSaved(null);
    setSync(null);
    setScreenAlert(null);
    setEditing(code);
    focusNext.current = () => firstRef.current;
  };
  /** Stable: called at each keystroke, sets state only when there is something to clear. */
  const onEdit = useCallback(() => {
    // Another body: another intent, so another key (409 IDEMPOTENCY_KEY_REUSED otherwise).
    renew();
    setFieldError((now) => (now === null ? now : null));
    setFormAlert((now) => (now === null ? now : null));
    setSaved((now) => (now === null ? now : null));
  }, [renew]);

  const doSave = (body: PolicyBody) => {
    if (editing === null) return;
    // Never without the network (CLAUDE.md §10.1; `navigator.onLine` read now), never twice at
    // once (a double click comes before `isPending` is drawn: the ref says it at once).
    if (!online || !navigator.onLine || pending || sending.current) return;
    sending.current = true;
    setFieldError(null);
    setFormAlert(null);
    const code = editing;
    const mine = opening.current;
    save.mutate(
      { code, body },
      {
        onSuccess: (policy) => {
          if (opening.current !== mine) return;
          // The form stays open, set to the answer (QA 19).
          setSaved(policy.version);
          setSync({ mode: "all" });
          focusNext.current = () => closeRef.current;
        },
        onError: (error) => {
          if (opening.current !== mine) return;
          const said = policyErrorKey(error, code);
          if (said.key === null) return;
          if (said.where === "screen") {
            setEditing(null);
            setScreenAlert(said.key);
            focusNext.current = () => screenAlertRef.current;
            return;
          }
          if (said.where === "field" && said.field !== undefined) {
            setFieldError({ field: said.field, key: said.key });
            const field = said.field;
            focusNext.current = () => fieldRefs.current.get(field);
            return;
          }
          if (error instanceof ApiError && error.code === "POLICY_NOT_WEAKENABLE") {
            // The box takes the state read again; the thresholds typed are kept.
            setSync({ mode: "active" });
          }
          setFormAlert({ key: said.key, retry: said.retry });
          focusNext.current = () => formAlertRef.current;
        },
        onSettled: () => {
          if (opening.current === mine) sending.current = false;
        },
      },
    );
  };

  const controls = (rule: RuleView) => {
    const { policy } = rule;
    if (!isEditable(policy)) return null;
    const opened = editing === policy.code;
    const busy = editing !== null && !opened;
    const disabled = busy || (!opened && !online);
    const describedBy = [busy && busyId, !opened && !online && offlineId].filter(Boolean).join(" ");
    return (
      <Button
        ref={(element) => {
          if (element === null) buttons.current.delete(policy.code);
          else buttons.current.set(policy.code, element);
        }}
        aria-label={t("policies.editLabel", { rule: rule.name })}
        aria-expanded={opened}
        aria-controls={opened ? formId : undefined}
        aria-disabled={disabled}
        aria-describedby={describedBy || undefined}
        onClick={() => {
          // A second click closes, as « Annuler » does.
          if (opened) close(policy.code);
          else if (!disabled) open(policy.code);
        }}
      >
        {t("policies.edit")}
      </Button>
    );
  };

  const form = (rule: RuleView) => {
    if (editing !== rule.policy.code) return null;
    return (
      <PolicyForm
        key={rule.policy.code}
        id={formId}
        policy={rule.policy}
        rule={rule.name}
        pending={pending}
        online={online}
        offlineId={offlineId}
        fieldError={fieldError}
        alert={formAlert}
        alertRef={formAlertRef}
        saved={saved}
        sync={sync}
        firstRef={firstRef}
        closeRef={closeRef}
        fieldRefs={fieldRefs}
        keep={keep}
        onEdit={onEdit}
        onSave={doSave}
        onCancel={() => close(rule.policy.code)}
      />
    );
  };

  const readError = policies.isError && items === undefined;
  const readKey = readError ? policiesReadErrorKey(policies.error) : null;

  return (
    <section aria-labelledby="policies-title">
      <Button variant="quiet" onClick={onBack}>
        {t("policies.back")}
      </Button>
      <div className="pub-head">
        <ScreenTitle id="policies-title" title={t("policies.title")} />
        <p>{t("policies.intro")}</p>
      </div>
      {!online && (
        <p id={offlineId} className="pub-note pub-note-warn">
          {t("policies.offline")}
        </p>
      )}
      {editing !== null && (
        <span id={busyId} className="sr-only">
          {t("policies.editBusy")}
        </span>
      )}
      {screenAlert !== null && (
        <div role="alert" tabIndex={-1} ref={screenAlertRef} className="pub-alert">
          <p>{t(screenAlert)}</p>
        </div>
      )}
      {policies.isPending && activeOrganizationId !== null && (
        <p role="status">{t("policies.loading")}</p>
      )}
      {readKey !== null && (
        <LoadError
          error={policies.error}
          messageKey={readKey}
          onRetry={() => void policies.refetch()}
        />
      )}
      {items !== undefined && items.length === 0 && <p>{t("policies.empty")}</p>}
      {families.length > 0 &&
        (wide ? (
          <PoliciesTable families={families} controls={controls} form={form} />
        ) : (
          <PoliciesCards families={families} controls={controls} form={form} />
        ))}
    </section>
  );
}
