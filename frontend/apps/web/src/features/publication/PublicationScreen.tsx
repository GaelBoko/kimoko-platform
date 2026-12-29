// "Publication" of a document (P5, E10.5a): what is published, how the portal presents it, the
// declaration, then save / authorize / cancel. Nothing is created on opening: the request exists
// from the first save. Rights, scope and checks are the API's; the screen only shows its answers.
// Once authorized, section 4 shows the checks (E10.5b): run them again, lift a doubt. Every
// write goes through `start()`: never offline, never twice at once.
// Once published, "Sur le portail" comes first (E12.5a), for whoever reads the document; what is
// below follows the right to read or to prepare a request.
import { Button, buttonVariants } from "@kimoko/ui";
import { Link, useNavigate } from "@tanstack/react-router";
import { type UseQueryResult } from "@tanstack/react-query";
import {
  type ReactNode,
  type RefObject,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";

import { ApiError, shouldRetry } from "../../api/client";
import { ConfirmDialog, type Confirmation } from "../documents/ConfirmDialog";
import { useOnline } from "../imports/useOnline";
import { LoadError } from "../session/LoadError";
import { ScreenTitle } from "../session/ScreenTitle";
import { useSession } from "../session/SessionProvider";
import { AuthorizeDialog } from "./AuthorizeDialog";
import { type CheckRow, toCorrect } from "./checks";
import { ChecksSection } from "./ChecksSection";
import { DeclarationSection } from "./DeclarationSection";
import {
  fieldError,
  overrideErrorKey,
  PublicationError,
  publicationErrorKey,
  recheckErrorKey,
} from "./errors";
import { secondFactorButton } from "./KeepFocus";
import { OverrideDialog } from "./OverrideDialog";
import { blankForm, formOf, type RequestForm, usePublicationActions } from "./mutations";
import { OptionsSection, useLicenseLabel } from "./OptionsSection";
import {
  afterRefusal,
  isActive,
  type Outcome,
  requestUnderWay,
  useFollowRequest,
  usePortal,
} from "./portal";
import { PortalSection } from "./PortalSection";
import {
  type ArchivedPage,
  type RequestVersion,
  useArchivedPages,
  useDocument,
  useLatestRequest,
  useRequest,
} from "./queries";
import { RequestHeader } from "./RequestHeader";
import { pageNumbers, type ScopeUpdate } from "./scope";
import { ScopeSection } from "./ScopeSection";

const notFound = (error: unknown) =>
  error instanceof ApiError && (error.status === 404 || error.status === 422);

type Gesture = "save" | "authorize" | "cancel" | "recheck" | "override";
const RUNNING = ["authorized", "checking"];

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
  // What the section says of the last action; another address is another matter.
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  // The request of a publication seen in force, with none in the address.
  const [followed, setFollowed] = useState<string | undefined>(undefined);
  if (requestId !== seen) {
    setSeen(requestId);
    // No request in the address is always a new form ("Préparer une publication").
    if (requestId === undefined || requestId !== createdHere.current) {
      createdHere.current = undefined;
      setOutcome(null);
      setFollowed(undefined);
      setPanel({ key: panel.key + 1, id: requestId });
    }
  }
  // Only the author prepares a request (`publication.request`, SECURITY_MODEL.md §5.3).
  const { me } = useSession();
  const isAuthor = record !== undefined && record.author_id === me.data?.id;
  const portal = usePortal(documentId, isAuthor);
  const { summary } = portal;
  // A reader given the address of the request: the section says it all, the request is a 404.
  const readable = isAuthor || summary?.request_id !== panel.id || portal.requestId !== undefined;
  const requested = readable ? panel.id : undefined;
  if (requested === undefined && portal.requestId !== undefined && portal.requestId !== followed) {
    setFollowed(portal.requestId);
  }
  // It ended while shown, by whoever's hand: its author stays on it instead of a blank form, and
  // prepares a new request when asked.
  const endedHere =
    requested === undefined &&
    isAuthor &&
    summary !== null &&
    !isActive(summary) &&
    summary.request_id === followed
      ? followed
      : undefined;
  const shownId = requested ?? portal.requestId ?? endedHere;
  const request = useRequest(shownId, online);
  useFollowRequest(documentId, request.data?.record, summary);
  // Once the publication is over, its author prepares another request, or goes on with the one
  // under way. Nothing is offered before the answer; a failed read still leaves "Préparer".
  const ended = summary !== null && !isActive(summary);
  const latest = useLatestRequest(documentId, isAuthor && ended);
  const underWay = isAuthor && ended ? requestUnderWay(latest.data, summary) : null;
  const mayPrepare =
    isAuthor && ended && underWay === null && (latest.data !== undefined || latest.isError);
  const asking = isAuthor && ended && latest.isPending && latest.fetchStatus !== "paused";
  // Drawn once, everything read (CLS); then kept: a publication read again does not take the
  // form away.
  const [drawn, setDrawn] = useState(false);
  if (portal.ready && !asking && record !== undefined && !drawn) setDrawn(true);
  const covered = portal.detail.data !== undefined && summary?.request_id === shownId;
  const headRef = useRef<HTMLParagraphElement>(null);
  // No blank form over an unknown: the publication may exist.
  const known = portal.list.data !== undefined;
  const hasPanel = shownId !== undefined || (isAuthor && known);
  const { refused, gone } = afterRefusal(outcome, portal);
  const hasSection = summary !== null || !known || refused;
  // No loading without end: the section says that the network is gone, or this does.
  const waitsForNetwork =
    !online && (pages.isPending || (shownId !== undefined && request.isPending));
  const titleRef = useRef<HTMLHeadingElement>(null);
  const [announced, setAnnounced] = useState(false);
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

  // The address that says it, so that "Préparer une publication" leads elsewhere.
  const createdRef = useRef(created);
  createdRef.current = created;
  useEffect(() => {
    if (endedHere !== undefined) createdRef.current(endedHere);
  }, [endedHere]);
  // Another request shown: the link that led to it is gone with the focus it had.
  useEffect(() => {
    const active = window.document.activeElement;
    if (panel.key > 0 && (active === null || active === window.document.body)) {
      titleRef.current?.focus();
    }
  }, [panel.key]);
  const offlineScreen = <p className="import-offline">{t("update.screenOffline")}</p>;

  return (
    <div className="register-screen pub-screen">
      <Link to="/documents/$documentId" params={{ documentId }}>
        <span aria-hidden="true" className="mr-1">
          ←
        </span>
        {t("publication.back")}
      </Link>
      {document.isPending &&
        (document.fetchStatus === "paused" ? (
          offlineScreen
        ) : (
          <p role="status">{t("publication.loading")}</p>
        ))}
      {document.isError && (
        <>
          {record === undefined && <ScreenTitle title={t("documents.fallbackTitle")} />}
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
            headingRef={titleRef}
          />
          {!archived ? (
            <div className="register-empty">
              <p>{t("publication.empty.noArchivedPage")}</p>
              <p className="muted">{t("publication.empty.noArchivedPageHelp")}</p>
            </div>
          ) : !drawn ? (
            <p role="status">{t("publication.loading")}</p>
          ) : (
            <>
              {hasSection && (
                <PortalSection
                  documentId={documentId}
                  portal={portal}
                  announced={announced}
                  mayPrepare={mayPrepare}
                  titleRef={titleRef}
                  online={online}
                  primary={covered || !hasPanel}
                  badgeRef={covered ? headRef : undefined}
                  next={
                    covered &&
                    (mayPrepare || underWay !== null) && (
                      <RequestLink documentId={documentId} request={underWay?.id} />
                    )
                  }
                  outcome={outcome}
                  onOutcome={setOutcome}
                />
              )}
              {gone ? null : !hasPanel ? (
                known &&
                summary === null && (
                  <div className="register-empty">
                    <p>{t("publication.empty.noRequest")}</p>
                    <p className="muted">{t("publication.live.authorOnly")}</p>
                  </div>
                )
              ) : waitsForNetwork ? (
                !hasSection && offlineScreen
              ) : pages.isError && pages.data === undefined ? (
                <LoadError
                  error={pages.error}
                  messageKey="publication.error.load"
                  onRetry={() => void pages.refetch()}
                />
              ) : pages.data === undefined ? (
                <p role="status">{t("publication.loading")}</p>
              ) : (
                <RequestPanel
                  // The request of the publication is not the form of a new one.
                  key={`${panel.key}-${requested === undefined ? (shownId ?? "") : ""}`}
                  documentId={documentId}
                  documentTitle={record.title}
                  pages={pages.data}
                  requestId={shownId}
                  request={request}
                  online={online}
                  covered={covered}
                  headRef={headRef}
                  onCreated={created}
                  onPublished={setAnnounced}
                />
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}

/** The way to a request under way, else to the form of a new one. */
function RequestLink({
  documentId,
  request,
}: {
  documentId: string;
  request?: string | undefined;
}) {
  const { t } = useTranslation();
  return (
    <p className="pub-actions">
      <Link
        to="/documents/$documentId/publication"
        params={{ documentId }}
        search={request === undefined ? {} : { request }}
        className={buttonVariants({ variant: "primary" })}
      >
        {t(`publication.actions.${request === undefined ? "prepare" : "open"}`)}
      </Link>
    </p>
  );
}

function RequestPanel({
  documentId,
  documentTitle,
  pages,
  requestId,
  request,
  online,
  covered,
  headRef,
  onCreated,
  onPublished,
}: {
  documentId: string;
  documentTitle: string;
  pages: ArchivedPage[];
  requestId: string | undefined;
  request: UseQueryResult<RequestVersion>;
  online: boolean;
  /** "Sur le portail" speaks of this very request: its state is said there, once. */
  covered: boolean;
  /** The state of the request, here or in that section: takes the focus of what is gone. */
  headRef: RefObject<HTMLParagraphElement>;
  onCreated: (id: string) => void;
  /** Published while shown, the focus being elsewhere: the section is to announce it. */
  onPublished: (announce: boolean) => void;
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
  // Section 4: what its live region says, and the doubt being lifted (its dialog keeps the
  // reason; the last one sent is kept for « Réessayer »).
  const [notice, setNotice] = useState("");
  const [overriding, setOverriding] = useState<CheckRow | null>(null);
  // Each opening mounts the dialog afresh: an empty reason.
  const [openings, setOpenings] = useState(0);
  const sentReason = useRef("");
  // A gesture said while the checks ran is not said again when they end (QA 4).
  const [seenState, setSeenState] = useState(rec?.state);
  if (rec?.state !== seenState) {
    setSeenState(rec?.state);
    if (RUNNING.includes(seenState ?? "") && !RUNNING.includes(rec?.state ?? "")) setNotice("");
  }
  // The section is memoized: it gets a callback that never changes.
  const overrideHandler = useRef<(row: CheckRow, from: HTMLElement) => void>(() => undefined);
  const onOverride = useCallback(
    (row: CheckRow, from: HTMLElement) => overrideHandler.current(row, from),
    [],
  );
  const checksHeadRef = useRef<HTMLHeadingElement>(null);
  const checksAlertRef = useRef<HTMLDivElement>(null);
  const recheckAlertRef = useRef<HTMLDivElement>(null);
  const reasonRef = useRef<HTMLTextAreaElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  // Where the focus goes when the override dialog closes (spec §5).
  const afterOverride = useRef<"opener" | "heading" | "alert" | "mfa">("opener");

  const actions = usePublicationActions(documentId, (saved) => {
    // A version this screen wrote: the form is where it comes from.
    setBase(saved);
    setDirty(false);
    if (saved.record.id !== requestId) onCreated(saved.record.id);
  });
  const { save, authorize, cancel, recheck, override } = actions;
  const all = [save, authorize, cancel, recheck, override] as const;
  const busy = all.some((mutation) => mutation.isPending);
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
  // A refused recheck takes the focus; the second-factor banner when it is the one that speaks.
  useEffect(() => {
    if (!recheck.isError) return;
    if (recheckErrorKey(recheck.error).key === null) secondFactorButton()?.focus();
    else recheckAlertRef.current?.focus();
  }, [recheck.isError, recheck.error]);
  useEffect(() => {
    const active = window.document.activeElement;
    if (done > 0 && (active === null || active === window.document.body)) {
      headRef.current?.focus();
    }
  }, [done, headRef]);
  // Published while shown: the section replaces the header, and the focus it may have had; with
  // the focus elsewhere, the section announces itself.
  const headed = useRef(false);
  useEffect(() => {
    const active = window.document.activeElement;
    if (covered && headed.current) {
      if (active === null || active === window.document.body) headRef.current?.focus();
      else onPublished(true);
    }
    headed.current = !covered;
  }, [covered, headRef, onPublished]);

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
    for (const mutation of all) mutation.reset();
    setNotice("");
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
  const doRecheck = () => {
    if (rec === undefined || !start("recheck")) return;
    recheck.mutate(rec.id, {
      onSuccess: () => {
        setNotice(t("publication.checks.recheckStarted"));
        headRef.current?.focus();
      },
      onSettled: sent,
    });
  };
  /** `reason`: trimmed and long enough (checked by the dialog); else the last one sent. */
  const doOverride = (reason: string = sentReason.current) => {
    if (rec === undefined || overriding === null) return;
    if (!start("override")) return;
    sentReason.current = reason;
    override.mutate(
      { resultId: overriding.result.id, requestId: rec.id, reason },
      {
        onSuccess: (data) => {
          setNotice(
            t(
              data.request_state === "ready"
                ? "publication.checks.override.doneReady"
                : "publication.checks.override.doneStill",
            ),
          );
          afterOverride.current = "heading";
          setOverriding(null);
        },
        onError: (error) => {
          const { where } = overrideErrorKey(error);
          if (where === "section" || where === "mfa") {
            afterOverride.current = where === "mfa" ? "mfa" : "alert";
            setOverriding(null);
          } else if (where === "field") {
            reasonRef.current?.focus();
          }
        },
        onSettled: sent,
      },
    );
  };
  const openOverride = (row: CheckRow, from: HTMLElement) => {
    if (!online || busy) return;
    opener.current = from;
    afterOverride.current = "opener";
    override.reset();
    // A new decision: a new key (another result, another reason).
    actions.reasonChanged();
    setOpenings((n) => n + 1);
    setOverriding(row);
  };
  overrideHandler.current = openOverride;
  const changeReason = () => {
    actions.reasonChanged();
    if (override.isError) override.reset();
  };
  const gestures: Record<Gesture, () => void> = {
    save: doSave,
    authorize: doAuthorize,
    cancel: doCancel,
    recheck: doRecheck,
    override: () => doOverride(),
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

  const recheckFailure = recheck.isError ? recheckErrorKey(recheck.error) : null;
  const overrideFailure = override.isError ? overrideErrorKey(override.error) : null;
  const fieldKey = overrideFailure?.where === "field" ? overrideFailure.key : null;
  const dialogError =
    overrideFailure?.where === "dialog" && overrideFailure.key !== null
      ? { key: overrideFailure.key, retry: overrideFailure.retry }
      : null;
  const needsCorrection = state === "needs_correction";

  return (
    <>
      {!covered && (
        <RequestHeader
          record={rec}
          online={online}
          offlineId={offlineId}
          headRef={headRef}
          corrections={needsCorrection ? toCorrect(rec?.last_check_run ?? null) : 0}
        >
          {(rec?.can.recheck === true || (needsCorrection && cancelButton)) && (
            <p className="pub-actions">
              {rec?.can.recheck === true && (
                <Button variant="primary" {...writeProps(doRecheck)}>
                  {t("publication.actions.recheck")}
                </Button>
              )}
              {needsCorrection && cancelButton}
            </p>
          )}
          {needsCorrection && rec?.can.recheck === false && (
            <p className="muted">{t("publication.checks.recheckRestricted")}</p>
          )}
          {recheckFailure?.key != null && (
            <div role="alert" tabIndex={-1} ref={recheckAlertRef} className="pub-alert">
              <p>{t(recheckFailure.key)}</p>
              {recheckFailure.retry && (
                <Button {...writeProps(doRecheck)}>{t("session.retry")}</Button>
              )}
            </div>
          )}
          {(state === "rejected" || state === "cancelled") && (
            <RequestLink documentId={documentId} />
          )}
        </RequestHeader>
      )}
      {scopeError && (
        <div role="alert" tabIndex={-1} ref={scopeAlertRef} className="pub-alert">
          <p>{t("publication.error.scopeNotArchivedUnknown")}</p>
        </div>
      )}
      <div className="pub-reg" ref={fieldsRef}>
        <ChecksSection
          record={rec}
          pages={pages}
          online={online}
          busy={busy}
          canOverride={needsCorrection && rec?.can.recheck === true}
          notice={notice}
          alert={overrideFailure?.where === "section" ? overrideFailure.key : null}
          alertRef={checksAlertRef}
          headingRef={checksHeadRef}
          offlineId={offlineId}
          onOverride={onOverride}
        />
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
            mfa: secondFactorButton,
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
      <OverrideDialog
        key={openings}
        open={overriding !== null}
        rule={overriding?.ruleName ?? ""}
        target={overriding?.targetLabel ?? ""}
        fieldError={fieldKey}
        error={dialogError}
        pending={override.isPending}
        offline={!online}
        reasonRef={reasonRef}
        returnFocus={() => {
          const targets = {
            opener: () => opener.current,
            heading: () => checksHeadRef.current,
            alert: () => checksAlertRef.current,
            mfa: secondFactorButton,
          };
          const target = targets[afterOverride.current]();
          // The opener may be gone with the results it belonged to.
          (target?.isConnected === true ? target : checksHeadRef.current)?.focus();
        }}
        onReasonChange={changeReason}
        onClose={() => {
          // While sending, the dialog stays open (QA 1): the answer is said in it.
          if (override.isPending) return;
          setOverriding(null);
          override.reset();
        }}
        onConfirm={doOverride}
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
