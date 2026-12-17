// Trust of a block and its sources (E4.5a, R18): badges, citations, "Non sourcé". Linking and
// unlinking are writes of the page: `Blocks` sends them with the shared `If-Match`.
import type { components } from "@kimoko/api-private";
import { Button, Unsourced } from "@kimoko/ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { useIdempotencyKey } from "../../api/idempotency";
import { useSession } from "../session/SessionProvider";
import type { Confirmation } from "./ConfirmDialog";
import { Qualify, type TrustChange } from "./Qualify";
import { Rights, type SensitivityChange } from "./Rights";

type Block = components["schemas"]["BlockOut"];
type Cited = components["schemas"]["BlockSourceOut"];
type SourceType = Cited["source_type"];
export type Citing = components["schemas"]["BlockSourceIn"];

const TYPES: SourceType[] = [
  "peer_reviewed",
  "institutional",
  "book",
  "technical_report",
  "testimony",
  "oral_source",
  "personal_document",
];

export function Sources({
  block,
  number,
  editable,
  busy,
  confirm,
  onCite,
  onRemove,
  onQualify,
  onSensitivity,
  onChanged,
}: {
  block: Block;
  number: number;
  editable: boolean;
  busy: boolean;
  onCite: (body: Citing, key: string, done: () => void) => void;
  onRemove: (sourceId: string, done: () => void) => void;
  confirm: (request: Confirmation) => void;
  onQualify: (body: TrustChange, key: string) => Promise<void>;
  onSensitivity: (change: SensitivityChange, done: () => void) => void;
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  // A live region that stays in the page: what it says is read when its text changes.
  const [notice, setNotice] = useState<string | null>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };
  return (
    <div className="mt-3 border-0 border-t border-solid border-rule pt-2">
      <Qualify
        block={block}
        number={number}
        editable={editable}
        busy={busy}
        confirm={confirm}
        onQualify={onQualify}
      />
      {block.sources.length > 0 && (
        <ul aria-label={t("sources.list", { number })} className="my-2 list-none p-0">
          {block.sources.map((source, index) => (
            <li
              key={source.id}
              className="flex items-start gap-3 border-0 border-t border-dotted border-rule py-2"
            >
              <div className="min-w-0 flex-1">
                <Reference source={source} />
              </div>
              {editable && (
                <Button
                  variant="link"
                  aria-disabled={busy}
                  aria-label={t("sources.removeFrom", { index: index + 1, number })}
                  onClick={() => {
                    if (busy) return;
                    setNotice(null);
                    // The button of the removed source is gone: the focus goes to the opener.
                    onRemove(source.id, () => {
                      setNotice("sources.removed");
                      opener.current?.focus();
                    });
                  }}
                >
                  {t("sources.remove")}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="flex flex-wrap items-center gap-3">
        {block.unsourced && <Unsourced />}
        {editable && (
          <Button
            ref={opener}
            aria-expanded={open}
            aria-label={t("sources.addTo", { number })}
            onClick={() => {
              setNotice(null);
              setOpen(!open);
            }}
          >
            {t("sources.add")}
          </Button>
        )}
      </p>
      <p role="status" className="register-ok m-0 empty:hidden">
        {notice === null ? null : t(notice)}
      </p>
      {editable && open && (
        <CiteForm
          number={number}
          busy={busy}
          onCite={(body, key, done) =>
            onCite(body, key, () => {
              setNotice("sources.cited");
              done();
            })
          }
          onClose={close}
        />
      )}
      <Rights
        block={block}
        number={number}
        editable={editable}
        busy={busy}
        confirm={confirm}
        onSensitivity={onSensitivity}
        onChanged={onChanged}
      />
    </div>
  );
}

function Reference({ source }: { source: Cited }) {
  const { t } = useTranslation();
  const details = [
    t(`sources.types.${source.source_type}`),
    source.type_confirmed ? null : t("sources.unconfirmed"),
    source.locator,
  ].filter(Boolean);
  return (
    <>
      <span className="font-serif">{source.reference_text}</span>
      <br />
      <span className="text-sm text-muted">{details.join(" · ")}</span>
      {/* Only http(s) addresses are accepted by the API; checked again before linking out. */}
      {source.url !== null && /^https?:\/\//i.test(source.url) && (
        <>
          <br />
          <a href={source.url} target="_blank" rel="noreferrer noopener">
            {source.url}
          </a>
        </>
      )}
      {source.archived_page !== null && (
        <>
          <br />
          <Link
            to="/documents/$documentId"
            params={{ documentId: source.archived_page.document_id }}
          >
            {t("sources.archivedPage", { number: source.archived_page.number })}
          </Link>
        </>
      )}
      {source.archived_page_hidden && (
        <>
          <br />
          <span className="text-sm text-muted">{t("sources.hiddenPage")}</span>
        </>
      )}
    </>
  );
}

const field = "my-3 grid gap-1";

function CiteForm({
  number,
  busy,
  onCite,
  onClose,
}: {
  number: number;
  busy: boolean;
  onCite: (body: Citing, key: string, done: () => void) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const intent = useIdempotencyKey();
  const [mode, setMode] = useState<"new" | "existing">("new");
  const [type, setType] = useState<SourceType | "">("");
  const [reference, setReference] = useState("");
  const [url, setUrl] = useState("");
  const [locator, setLocator] = useState("");
  const [authorIdentified, setAuthorIdentified] = useState(false);
  const [dateKnown, setDateKnown] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [tried, setTried] = useState(false);
  const typeInput = useRef<HTMLSelectElement>(null);
  const referenceInput = useRef<HTMLInputElement>(null);
  const urlInput = useRef<HTMLInputElement>(null);
  useEffect(() => typeInput.current?.focus(), []);

  const missing = {
    type: type === "",
    reference: reference.trim() === "",
    url: url.trim() !== "" && !/^https?:\/\/\S+$/i.test(url.trim()),
  };
  /** Another body is another intent: it must not reuse the key of the previous one. */
  const changed =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      set(value);
      intent.renew();
    };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTried(true);
    if (busy) return;
    const where = locator.trim() || null;
    if (mode === "existing") {
      if (picked !== null) onCite({ source_id: picked, locator: where }, intent.key, onClose);
      return;
    }
    if (type === "" || missing.reference || missing.url) {
      const first = missing.type ? typeInput : missing.reference ? referenceInput : urlInput;
      first.current?.focus();
      return;
    }
    onCite(
      {
        source: {
          source_type: type,
          reference_text: reference.trim(),
          url: url.trim() || null,
          // Unchecked says nothing: not that the author or the date are unknown.
          author_identified: authorIdentified || null,
          date_known: dateKnown || null,
        },
        locator: where,
      },
      intent.key,
      onClose,
    );
  };

  const problem = (name: string, show: boolean, key: string) =>
    tried && show ? (
      <span id={`${id}-${name}-error`} className="text-sm text-late">
        {t(key)}
      </span>
    ) : null;
  const invalid = (name: string, show: boolean) =>
    tried && show ? { "aria-invalid": true, "aria-describedby": `${id}-${name}-error` } : {};

  return (
    <form
      noValidate
      aria-label={t("sources.form", { number })}
      onSubmit={submit}
      className="border border-t-3 border-solid border-rule border-t-late bg-sheet px-4 pb-4"
    >
      <fieldset>
        <legend className="sr-only">{t("sources.origin")}</legend>
        {(["new", "existing"] as const).map((value) => (
          <label key={value}>
            <input
              type="radio"
              name={`${id}-mode`}
              checked={mode === value}
              onChange={() => {
                changed(setMode)(value);
                setTried(false);
              }}
            />
            {t(`sources.${value}`)}
          </label>
        ))}
      </fieldset>
      {mode === "new" ? (
        <>
          <p className={field}>
            <label htmlFor={`${id}-type`}>{t("sources.type")}</label>
            <select
              ref={typeInput}
              id={`${id}-type`}
              value={type}
              {...invalid("type", missing.type)}
              onChange={(event) => changed(setType)(event.target.value as SourceType | "")}
            >
              <option value="">{t("sources.choose")}</option>
              {TYPES.map((value) => (
                <option key={value} value={value}>
                  {t(`sources.types.${value}`)}
                </option>
              ))}
            </select>
            {problem("type", missing.type, "sources.typeMissing")}
          </p>
          <p className={field}>
            <label htmlFor={`${id}-reference`}>{t("sources.reference")}</label>
            <input
              ref={referenceInput}
              id={`${id}-reference`}
              value={reference}
              maxLength={4000}
              placeholder={t("sources.referenceHint")}
              {...invalid("reference", missing.reference)}
              onChange={(event) => changed(setReference)(event.target.value)}
            />
            {problem("reference", missing.reference, "sources.referenceMissing")}
          </p>
          <p className={field}>
            <label htmlFor={`${id}-url`}>{t("sources.url")}</label>
            <input
              ref={urlInput}
              id={`${id}-url`}
              type="url"
              value={url}
              maxLength={2000}
              {...invalid("url", missing.url)}
              onChange={(event) => changed(setUrl)(event.target.value)}
            />
            {problem("url", missing.url, "sources.urlInvalid")}
          </p>
          <fieldset>
            <label>
              <input
                type="checkbox"
                checked={authorIdentified}
                onChange={(event) => changed(setAuthorIdentified)(event.target.checked)}
              />
              {t("sources.authorIdentified")}
            </label>
            <label>
              <input
                type="checkbox"
                checked={dateKnown}
                onChange={(event) => changed(setDateKnown)(event.target.checked)}
              />
              {t("sources.dateKnown")}
            </label>
          </fieldset>
        </>
      ) : (
        <Search picked={picked} onPick={changed(setPicked)} />
      )}
      {problem("pick", mode === "existing" && picked === null, "sources.pickMissing")}
      <p className={field}>
        <label htmlFor={`${id}-locator`}>{t("sources.locator")}</label>
        <input
          id={`${id}-locator`}
          value={locator}
          maxLength={500}
          placeholder={t("sources.locatorHint")}
          onChange={(event) => changed(setLocator)(event.target.value)}
        />
      </p>
      <p className="m-0 flex flex-wrap gap-2">
        <Button type="submit" aria-disabled={busy}>
          {t("sources.submit")}
        </Button>
        <Button onClick={onClose}>{t("sources.cancel")}</Button>
      </p>
    </form>
  );
}

/** Sources already visible to me (H-34): mine and those of the pages I can read. */
function Search({ picked, onPick }: { picked: string | null; onPick: (id: string) => void }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const id = useId();
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  // Weak connections: one request once typing pauses, not one per letter.
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed.trim()), 300);
    return () => clearTimeout(timer);
  }, [typed]);
  const found = useQuery({
    queryKey: ["sources", activeOrganizationId, q],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/sources", {
        params: { query: { limit: 20, ...(q === "" ? {} : { q }) } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data.items;
    },
  });
  return (
    <>
      <p className={field}>
        <label htmlFor={`${id}-q`}>{t("sources.search")}</label>
        <input
          id={`${id}-q`}
          type="search"
          value={typed}
          maxLength={200}
          aria-describedby={`${id}-scope`}
          onChange={(event) => setTyped(event.target.value)}
        />
        <span id={`${id}-scope`} className="text-sm text-muted">
          {t("sources.searchScope")}
        </span>
      </p>
      {found.isPending && <p role="status">{t("sources.searching")}</p>}
      {found.isError && (
        <p role="alert">
          {t("sources.searchFailed")}{" "}
          <Button onClick={() => void found.refetch()}>{t("sources.retry")}</Button>
        </p>
      )}
      {found.data?.length === 0 && <p role="status">{t("sources.noResult")}</p>}
      {found.data !== undefined && found.data.length > 0 && (
        <ul aria-label={t("sources.results")} className="m-0 max-h-64 list-none overflow-auto p-0">
          {found.data.map((source) => (
            <li key={source.id} className="border-0 border-t border-dotted border-rule">
              <label className="flex min-h-11 items-start gap-2 py-2">
                <input
                  type="radio"
                  name={`${id}-pick`}
                  checked={picked === source.id}
                  onChange={() => onPick(source.id)}
                />
                <span>
                  {source.reference_text}
                  <br />
                  <span className="text-sm text-muted">
                    {t(`sources.types.${source.source_type}`)}
                  </span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
