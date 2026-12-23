// "Publication" of a document (P5, E10.5a): what is published, how the portal presents it, the
// declaration, then save / authorize / cancel. Nothing is created on opening: the request exists
// from the first save. Rights, scope and checks are the API's; the screen only shows its answers.
// The checks (table, recheck, lifting a doubt) come with E10.5b.
import { Button, buttonVariants } from "@kimoko/ui";
import { Link, useNavigate } from "@tanstack/react-router";
import { type UseQueryResult } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, shouldRetry } from "../../api/client";
import { ConfirmDialog, type Confirmation } from "../documents/ConfirmDialog";
import { useOnline } from "../imports/useOnline";
import { LoadError } from "../session/LoadError";
import { SECOND_FACTOR_BANNER_ID } from "../session/Workspace";
import { ScreenTitle } from "../session/ScreenTitle";
import { AuthorizeDialog } from "./AuthorizeDialog";
import { DeclarationSection } from "./DeclarationSection";
import { fieldError, PublicationError, publicationErrorKey } from "./errors";
import { blankForm, formOf, type RequestForm, usePublicationActions } from "./mutations";
import { OptionsSection, useLicenseLabel } from "./OptionsSection";
import {
  type ArchivedPage,
  type RequestVersion,
  useArchivedPages,
  useDocument,
  useRequest,
} from "./queries";
import { RequestHeader } from "./RequestHeader";
import { pageNumbers, type ScopeUpdate } from "./scope";
import { ScopeSection } from "./ScopeSection";

const notFound = (error: unknown) =>
  error instanceof ApiError && (error.status === 404 || error.status === 422);

type Gesture = "save" | "authorize" | "cancel";

export function PublicationScreen({
  documentId,
  requestId,
}: {
  documentId: string;
  requestId: string | undefined;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const online = useOnline();
  const document = useDocument(documentId);
  const record = document.data;
  const archived = record !== undefined && record.state !== "in_construction";
  // Read alongside the document, not after it: for a document under construction the list is
  // empty and not shown.
  const pages = useArchivedPages(documentId, true);

  // The request worked on. Its first save puts it in the URL without starting the panel again
  // (the form and the action under way are kept); another address does start it again. The id
  // created here is held in a ref: the router may draw the new URL before the state that knows
  // it, and the panel must not be started again then.
  const createdHere = useRef<string | undefined>(undefined);
  const [seen, setSeen] = useState(requestId);
  const [panel, setPanel] = useState({ key: 0, id: requestId });
  if (requestId !== seen) {
    setSeen(requestId);
    if (requestId !== createdHere.current) {
      createdHere.current = undefined;
      setPanel({ key: panel.key + 1, id: requestId });
    }
  }
  const request = useRequest(panel.id, online);
  const created = (id: string) => {
    if (id === createdHere.current) return;
    createdHere.current = id;
    setPanel((current) => ({ key: current.key, id }));
    void navigate({
      to: "/documents/$documentId/publication",
      params: { documentId },
      search: { request: id },
      replace: true,
    });
  };

  return (
    <div className="register-screen pub-screen">
      <Link to="/documents/$documentId" params={{ documentId }}>
        <span aria-hidden="true" className="mr-1">
          ←
        </span>
        {t("publication.back")}
      </Link>
      {document.isPending && <p role="status">{t("publication.loading")}</p>}
      {document.isError && (
        <>
          <ScreenTitle title={t("documents.fallbackTitle")} />
          <LoadError
            error={document.error}
            messageKey={
              notFound(document.error) ? "publication.error.notFound" : "publication.error.load"
            }
            onRetry={() => void document.refetch()}
          />
        </>
      )}
      {record !== undefined && (
        <>
          <ScreenTitle
            title={t("publication.title", { title: record.title })}
            // The title stops at three lines (styles.css): the whole of it on pointing.
            hint={t("publication.title", { title: record.title })}
          />
          {!archived ? (
            <div className="register-empty">
              <p>{t("publication.empty.noArchivedPage")}</p>
              <p className="muted">{t("publication.empty.noArchivedPageHelp")}</p>
            </div>
          ) : pages.isError ? (
            <LoadError
              error={pages.error}
              messageKey="publication.error.load"
              onRetry={() => void pages.refetch()}
            />
          ) : pages.data === undefined ? (
            <p role="status">{t("publication.loading")}</p>
          ) : (
            <RequestPanel
              key={panel.key}
              documentId={documentId}
              documentTitle={record.title}
              pages={pages.data}
              requestId={panel.id}
              request={request}
              online={online}
              onCreated={created}
            />
          )}
        </>
      )}
    </div>
  );
}

function RequestPanel({
  documentId,
  documentTitle,
  pages,
  requestId,
  request,
  online,
  onCreated,
}: {
  documentId: string;
  documentTitle: string;
  pages: ArchivedPage[];
  requestId: string | undefined;
  request: UseQueryResult<RequestVersion>;
  online: boolean;
  onCreated: (id: string) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const version: RequestVersion | undefined = request.data;
  const rec = version?.record;
  const [form, setForm] = useState<RequestForm | null>(requestId === undefined ? blankForm : null);
  // The version the form comes from: its `ETag` is the one a write presents (`If-Match`). A
  // cached copy may be drawn before the request is read again: when the read brings another
  // version, an untouched form follows it; an edited one keeps its origin, so that the server
  // answers 412 instead of taking an input made on a stale copy.
  const [base, setBase] = useState<RequestVersion | undefined>(undefined);
  const [dirty, setDirty] = useState(false);
  if (
    version !== undefined &&
    (base === undefined || version.etag !== base.etag) &&
    (form === null || !dirty)
  ) {
    setBase(version);
    setForm(formOf(version.record));
  }
  const [declared, setDeclared] = useState(false);
  const [declarationChanged, setDeclarationChanged] = useState(false);
  const [authorizing, setAuthorizing] = useState(false);
  const [cancelling, setCancelling] = useState<Confirmation | null>(null);
  const [saved, setSaved] = useState(false);
  // Bumped when an action is done: if what had the focus is gone with it, the state takes it.
  const [done, setDone] = useState(0);
  const licenseRef = useRef<HTMLSelectElement>(null);
  const boxRef = useRef<HTMLInputElement>(null);
  const authorizeRef = useRef<HTMLButtonElement>(null);
  const headRef = useRef<HTMLParagraphElement>(null);
  // Where the focus goes when the authorize dialog closes: its opener, the field a refusal
  // names, the declaration box, the state of the request, or the second-factor banner.
  const afterClose = useRef<"opener" | "field" | "box" | "head" | "mfa">("opener");
  const fieldsRef = useRef<HTMLDivElement>(null);
  const bannerRef = useRef<HTMLDivElement>(null);
  const scopeAlertRef = useRef<HTMLDivElement>(null);
  // "Réessayer" runs the gesture again as the screen is now (request read since, same key).
  const retry = useRef<Gesture>("save");
  // A write under way, known before its pending state is drawn.
  const sending = useRef(false);
  const licenseLabel = useLicenseLabel();

  const actions = usePublicationActions(documentId, (saved) => {
    // A version this screen wrote: the form is where it comes from.
    setBase(saved);
    setDirty(false);
    if (saved.record.id !== requestId) onCreated(saved.record.id);
  });
  const { save, authorize, cancel } = actions;
  const busy = save.isPending || authorize.isPending || cancel.isPending;
  const failed = [authorize, save, cancel].find((mutation) => mutation.isError)?.error ?? null;
  const field = fieldError(failed);
  const conflict = failed instanceof ApiError && failed.code === "VERSION_CONFLICT";
  const scopeError = rec?.scope_error != null;

  // A refusal is announced and takes the focus: on its field, else on the banner.
  const refusalTarget = () =>
    fieldsRef.current?.querySelector<HTMLElement>("[aria-invalid='true']") ?? bannerRef.current;
  useEffect(() => {
    if (failed !== null && !authorizing) refusalTarget()?.focus();
  }, [failed, authorizing]);
  useEffect(() => {
    if (scopeError) scopeAlertRef.current?.focus();
  }, [scopeError]);
  useEffect(() => {
    const active = window.document.activeElement;
    if (done > 0 && (active === null || active === window.document.body)) {
      headRef.current?.focus();
    }
  }, [done]);

  /** Any edit: the form changes, and a failed action is no longer what the screen says. */
  const edit = (next: (form: RequestForm) => RequestForm) => {
    setForm((current) => (current === null ? current : next(current)));
    setDirty(true);
    setSaved(false);
    actions.formChanged();
    if (!conflict) {
      for (const mutation of [save, authorize, cancel]) if (mutation.isError) mutation.reset();
    }
  };
  // The scope tree is memoized: it gets a callback that never changes.
  const editRef = useRef(edit);
  useEffect(() => {
    editRef.current = edit;
  });
  const onScope = useCallback(
    (update: ScopeUpdate) =>
      editRef.current((current) => ({ ...current, scope: update(current.scope) })),
    [],
  );

  if (request.isError && rec === undefined) {
    return (
      <LoadError
        error={request.error}
        messageKey={
          notFound(request.error) ? "publication.error.notFound" : "publication.error.load"
        }
        onRetry={() => void request.refetch()}
      />
    );
  }
  if (form === null) return <p role="status">{t("publication.loading")}</p>;

  const state = rec?.state ?? "new";
  const editable = rec === undefined || rec.state === "draft";
  const declarable = editable || state === "awaiting_authorization";
  // What is shown read-only is the request as saved, not an edit left unsaved.
  const shown = editable || rec === undefined ? form : formOf(rec);
  const change = (patch: Partial<RequestForm>) => edit((current) => ({ ...current, ...patch }));

  /**
   * Start of a write: never without the network (CLAUDE.md §10.1; `navigator.onLine` read now,
   * a dialog may have been opened online), never twice at once (a double click comes before
   * `isPending` is drawn: the ref says it at once).
   */
  const start = (gesture: Gesture) => {
    if (!online || !navigator.onLine || busy || sending.current) return false;
    sending.current = true;
    retry.current = gesture;
    for (const mutation of [save, authorize, cancel]) mutation.reset();
    return true;
  };
  const sent = () => {
    sending.current = false;
  };
  const doSave = () => {
    if (!start("save")) return;
    save.mutate(
      { version: base, form },
      {
        onSuccess: () => {
          setSaved(true);
          setDone((n) => n + 1);
        },
        onSettled: sent,
      },
    );
  };
  const doAuthorize = () => {
    if (!start("authorize")) return;
    authorize.mutate(
      { version: base, form, dirty },
      {
        onSuccess: () => {
          afterClose.current = "head";
          setAuthorizing(false);
        },
        onError: (error) => {
          if (error instanceof ApiError && error.code === "MFA_REQUIRED") {
            // The dialog would hide the banner that says what to do: it gives way to it.
            afterClose.current = "mfa";
            setAuthorizing(false);
          } else if (error instanceof ApiError && error.code === "DECLARATION_REQUIRED") {
            setDeclared(false);
            setDeclarationChanged(true);
            afterClose.current = "box";
            setAuthorizing(false);
          } else if (fieldError(error) !== null) {
            afterClose.current = "field";
            setAuthorizing(false);
          }
        },
        onSettled: sent,
      },
    );
  };
  const doCancel = () => {
    if (rec === undefined || !start("cancel")) return;
    cancel.mutate(rec.id, { onSuccess: () => setDone((n) => n + 1), onSettled: sent });
  };
  const gestures: Record<Gesture, () => void> = {
    save: doSave,
    authorize: doAuthorize,
    cancel: doCancel,
  };
  const reload = async () => {
    const fresh = await request.refetch();
    if (fresh.data !== undefined) {
      setBase(fresh.data);
      setForm(formOf(fresh.data.record));
    }
    setDirty(false);
    for (const mutation of [save, authorize, cancel]) mutation.reset();
    setDone((n) => n + 1);
  };

  const missingLicense = form.license === "";
  const missing = missingLicense || !declared;
  const canAuthorize =
    rec === undefined ||
    (rec.state === "draft" && rec.can.submit && rec.scope_error === null) ||
    (rec.state === "awaiting_authorization" && rec.can.authorize);
  const openAuthorize = () => {
    if (!online || busy) return;
    if (missingLicense && editable) licenseRef.current?.focus();
    else if (!declared) boxRef.current?.focus();
    else if (!missingLicense) {
      afterClose.current = "opener";
      setAuthorizing(true);
    }
  };
  const askCancel = () => {
    if (!online || busy || rec === undefined) return;
    setCancelling({
      title: t("publication.confirm.cancel.title"),
      text: t("publication.confirm.cancel.body"),
      action: t("publication.actions.cancel"),
      onConfirm: doCancel,
    });
  };

  const message = failed === null ? null : publicationErrorKey(failed);
  const numbers =
    failed instanceof PublicationError && failed.code === "SCOPE_NOT_ARCHIVED"
      ? pageNumbers(failed.pageIds, pages)
      : null;
  // The screen's copy holds the ref (focus); the dialog's, which may outlive its closing for a
  // moment, does not.
  const alertBox = (screenCopy: boolean): ReactNode =>
    message === null ||
    // A field shows its own refusal, when it can be changed.
    (field !== null && field.field !== "scope" && editable) ||
    message === "publication.declaration.changed" ? null : (
      <div
        role="alert"
        tabIndex={-1}
        ref={screenCopy ? bannerRef : undefined}
        className="pub-alert"
      >
        <p>
          {message === "publication.error.scopeNotArchived" && numbers === null
            ? t("publication.error.scopeNotArchivedUnknown")
            : t(message, { numbers: numbers?.join(", ") })}
        </p>
        {conflict && (
          <Button onClick={() => void reload()}>{t("publication.actions.reload")}</Button>
        )}
        {!conflict && shouldRetry(0, failed) && (
          <Button onClick={() => gestures[retry.current]()}>{t("session.retry")}</Button>
        )}
      </div>
    );

  const offlineId = `${id}-offline`;
  const hintId = `${id}-authorize-hint`;
  const writeProps = (onClick: () => void) => ({
    "aria-disabled": !online || busy,
    "aria-describedby": online ? undefined : offlineId,
    onClick,
  });
  const cancelButton = rec?.can.cancel === true && (
    <Button variant="link" {...writeProps(askCancel)}>
      {t("publication.actions.cancel")}
    </Button>
  );
  const saveButton = (primary: boolean) =>
    (rec === undefined || rec.can.update) && (
      <Button variant={primary ? "primary" : "outline"} {...writeProps(doSave)}>
        {t("publication.actions.save")}
      </Button>
    );

  const recapScope =
    rec?.resolved_scope != null && !dirty
      ? t("publication.scope.summary", { count: rec.resolved_scope.pages.length })
      : t(`publication.scope.mode.${form.scope.mode}`);

  return (
    <>
      <RequestHeader record={rec} online={online} offlineId={offlineId} headRef={headRef}>
        {state === "needs_correction" && cancelButton && (
          <p className="pub-actions">{cancelButton}</p>
        )}
        {(state === "rejected" || state === "cancelled") && (
          <p className="pub-actions">
            <Link
              to="/documents/$documentId/publication"
              params={{ documentId }}
              search={{}}
              className={buttonVariants({ variant: "primary" })}
            >
              {t("publication.actions.prepare")}
            </Link>
          </p>
        )}
      </RequestHeader>
      {scopeError && (
        <div role="alert" tabIndex={-1} ref={scopeAlertRef} className="pub-alert">
          <p>{t("publication.error.scopeNotArchivedUnknown")}</p>
        </div>
      )}
      <div className="pub-reg" ref={fieldsRef}>
        <ScopeSection
          draft={shown.scope}
          pages={pages}
          record={rec}
          editable={editable}
          dirty={dirty || rec === undefined}
          onChange={onScope}
        />
        <OptionsSection
          form={shown}
          editable={editable}
          error={field}
          licenseRef={licenseRef}
          onChange={change}
        />
        {declarable && (
          <DeclarationSection
            declared={declared}
            changed={declarationChanged}
            boxRef={boxRef}
            onDeclared={(value) => {
              setDeclared(value);
              if (value) setDeclarationChanged(false);
            }}
          >
            {!authorizing && alertBox(true)}
            {saved && !dirty && (
              <p role="status" className="register-ok">
                {t("publication.saved")}
              </p>
            )}
            <p className="pub-actions">
              {canAuthorize && (
                <Button
                  ref={authorizeRef}
                  variant="primary"
                  aria-disabled={!online || busy || missing}
                  aria-describedby={
                    [missing && hintId, !online && offlineId].filter(Boolean).join(" ") || undefined
                  }
                  onClick={openAuthorize}
                >
                  {t("publication.actions.authorize")}
                </Button>
              )}
              {editable && saveButton(scopeError)}
              {cancelButton}
            </p>
            {canAuthorize && missing && (
              <p id={hintId} className="muted">
                {t("publication.actions.authorizeHint")}
              </p>
            )}
            {state === "awaiting_authorization" && !canAuthorize && (
              <p className="muted">{t("publication.restricted.byRole")}</p>
            )}
          </DeclarationSection>
        )}
      </div>
      {!declarable && alertBox(true)}
      <AuthorizeDialog
        open={authorizing}
        recap={{
          document: documentTitle,
          scope: recapScope,
          // Counted by the server only: none before its first answer, nor for unsaved edits.
          forcedOut:
            rec === undefined || dirty
              ? null
              : (rec.warnings.find((w) => w.code === "SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT")
                  ?.count ?? 0),
          license: licenseLabel(form.license),
          download: t(`publication.options.download.${form.download}`),
        }}
        pending={authorize.isPending}
        offline={!online}
        error={authorize.isError ? alertBox(false) : null}
        returnFocus={() => {
          const targets = {
            opener: () => authorizeRef.current,
            field: refusalTarget,
            box: () => boxRef.current,
            head: () => headRef.current,
            mfa: () =>
              window.document
                .getElementById(SECOND_FACTOR_BANNER_ID)
                ?.querySelector<HTMLElement>("button") ?? null,
          };
          const target = targets[afterClose.current]();
          // The opener may be gone with the state it belonged to.
          (target?.isConnected === true ? target : headRef.current)?.focus();
        }}
        onClose={() => {
          setAuthorizing(false);
          if (!authorize.isPending) authorize.reset();
        }}
        onConfirm={doAuthorize}
      />
      <ConfirmDialog
        request={cancelling}
        onClose={() => setCancelling(null)}
        returnFocus={headRef}
        confirmDisabledReason={online ? undefined : t("publication.offline")}
      />
    </>
  );
}
