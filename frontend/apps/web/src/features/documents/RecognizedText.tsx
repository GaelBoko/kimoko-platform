// "Texte reconnu" of an archived page (E6.5): what the machine read in each block, and its
// derived files. It is a proposal of the machine, never the sealed content (the original is):
// engine and quality are always shown. Links of files live 60 s: asked one by one, on demand.
import type { components } from "@kimoko/api-private";
import { Button } from "@kimoko/ui";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, codeOf } from "../../api/client";
import { LoadError } from "../session/LoadError";
import { useSession } from "../session/SessionProvider";
import { documentErrorKey, readErrorKey } from "./errors";
import { slicesOf } from "./textSlices";

type BlockText = components["schemas"]["BlockTextOut"];
type Derived = components["schemas"]["DerivedFileOut"];
type Recognised = components["schemas"]["RecognisedTextOut"];

/** The button comes back a little before the link ends, so that no dead link is offered. */
const EXPIRY_MARGIN_MS = 2000;
/** `setTimeout` takes a 32-bit delay: a longer one would fire at once. */
const MAX_TIMEOUT_MS = 2 ** 31 - 1;

function useSize() {
  const { i18n } = useTranslation();
  return (bytes: number) => {
    const mega = bytes >= 1_000_000;
    return new Intl.NumberFormat(i18n.language, {
      style: "unit",
      unit: mega ? "megabyte" : "kilobyte",
      maximumFractionDigits: mega ? 1 : 0,
    }).format(mega ? bytes / 1_000_000 : Math.max(1, bytes / 1000));
  };
}

function failureKey(error: unknown): string {
  if (error instanceof ApiError && error.code === "PAGE_NOT_ARCHIVED") {
    return "recognizedText.notArchived";
  }
  return readErrorKey(error) ?? "documents.errors.generic";
}

export function RecognizedText({ pageId }: { pageId: string }) {
  const { t } = useTranslation();
  const { api, activeOrganizationId } = useSession();
  const text = useQuery({
    queryKey: ["page-text", activeOrganizationId, pageId],
    enabled: activeOrganizationId !== null,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/api/v1/pages/{page_id}/text", {
        params: { path: { page_id: pageId } },
      });
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
  });
  return (
    <section className="recognized" aria-labelledby={`recognized-${pageId}`}>
      <h2 id={`recognized-${pageId}`}>{t("recognizedText.heading")}</h2>
      {text.isPending && <p role="status">{t("recognizedText.loading")}</p>}
      {text.isError && (
        <LoadError
          error={text.error}
          messageKey={failureKey(text.error)}
          onRetry={() => void text.refetch()}
        />
      )}
      {text.data !== undefined && (
        <>
          <p className="register-note">{t("recognizedText.notice")}</p>
          {text.data.blocks.map((block, index) => (
            <Block key={block.block_id} pageId={pageId} block={block} number={index + 1} />
          ))}
        </>
      )}
    </section>
  );
}

function Block({ pageId, block, number }: { pageId: string; block: BlockText; number: number }) {
  const { t } = useTranslation();
  const layout = block.text?.layout_file_id ?? null;
  return (
    <article className="recognized-block" aria-label={t("recognizedText.block", { number })}>
      <h3>{t("recognizedText.block", { number })}</h3>
      {block.text === null ? <p>{t("recognizedText.none")}</p> : <Text recognised={block.text} />}
      {(block.derivatives.length > 0 || layout !== null) && (
        <ul className="recognized-files" aria-label={t("recognizedText.derivatives")}>
          {block.derivatives.map((file) => (
            <li key={file.file_id}>
              <DerivedFile pageId={pageId} number={number} file={file} />
            </li>
          ))}
          {layout !== null && (
            <li>
              <DerivedFile
                pageId={pageId}
                number={number}
                file={{ file_id: layout, kind: "layout" }}
              />
            </li>
          )}
        </ul>
      )}
    </article>
  );
}

function Text({ recognised }: { recognised: Recognised }) {
  const { t } = useTranslation();
  const [count, setCount] = useState(1);
  const slices = slicesOf(recognised.plain_text, count);
  const shown = slices.reduce((total, slice) => total + slice.length, 0);
  const total = recognised.plain_text.length;
  return (
    <>
      <p className="recognized-engine">
        {t("recognizedText.engine", {
          engine: recognised.engine,
          version: recognised.engine_version,
        })}
        {" · "}
        {recognised.quality_score === null
          ? t("recognizedText.qualityUnknown")
          : t("recognizedText.quality", { percent: Math.round(recognised.quality_score * 100) })}
      </p>
      {slices.map((slice, index) => (
        // Slices never change order: the index is their identity.
        <p key={index} className="recognized-text">
          {slice}
        </p>
      ))}
      {shown < total && (
        <p>
          <span role="status">{t("recognizedText.shown", { shown, total })}</span>{" "}
          <Button onClick={() => setCount(count + 1)}>{t("recognizedText.more")}</Button>
        </p>
      )}
    </>
  );
}

type FileRef = Pick<Derived, "file_id" | "kind"> & Partial<Derived>;

function DerivedFile({ pageId, number, file }: { pageId: string; number: number; file: FileRef }) {
  const { t } = useTranslation();
  const { api } = useSession();
  const size = useSize();
  const kind = t(`recognizedText.kinds.${file.kind}`, { defaultValue: file.kind });
  const [broken, setBroken] = useState(false);
  const link = useMutation({
    retry: false,
    mutationFn: async () => {
      const { data, error, response } = await api.GET(
        "/api/v1/pages/{page_id}/derived-files/{file_id}:download-url",
        { params: { path: { page_id: pageId, file_id: file.file_id } } },
      );
      if (data === undefined) throw new ApiError(response.status, codeOf(error));
      return data;
    },
  });
  const { data, reset } = link;
  // A link is never kept past its `expires_at`: the button comes back and asks for a new one.
  useEffect(() => {
    if (data === undefined) return;
    const wait = Date.parse(data.expires_at) - Date.now() - EXPIRY_MARGIN_MS;
    const timer = setTimeout(
      () => {
        reset();
        setBroken(false);
      },
      Math.min(Math.max(0, wait), MAX_TIMEOUT_MS),
    );
    return () => clearTimeout(timer);
  }, [data, reset]);
  const thumbnail = file.kind === "thumbnail";
  const failure = link.error === null ? null : documentErrorKey(link.error);
  const ask = () => {
    if (link.isPending) return;
    setBroken(false);
    link.mutate();
  };
  return (
    <>
      {file.media_type !== undefined && file.size_bytes !== undefined && (
        <span className="file-print">
          {t("recognizedText.fileFacts", {
            type: file.media_type,
            size: size(file.size_bytes),
            engine: file.engine,
            version: file.engine_version,
          })}{" "}
        </span>
      )}
      {data === undefined ? (
        <Button aria-disabled={link.isPending} onClick={ask}>
          {t(thumbnail ? "recognizedText.showThumbnail" : "recognizedText.openFile", {
            kind,
            number,
          })}
        </Button>
      ) : thumbnail && !broken ? (
        <img
          src={data.url}
          alt={t("recognizedText.thumbnailAlt", { number })}
          // A link that ran out under the image: say so, and let the reader ask for a new one.
          onError={() => {
            setBroken(true);
            reset();
          }}
        />
      ) : (
        <a href={data.url} target="_blank" rel="noreferrer">
          {t("recognizedText.fileLink", { kind, number })}
        </a>
      )}
      {broken && <span role="alert">{t("recognizedText.expired")}</span>}
      {failure !== null && <span role="alert">{t(failure)}</span>}
      {(broken || failure !== null) && (
        <Button onClick={ask}>{t("recognizedText.retryFile")}</Button>
      )}
    </>
  );
}
