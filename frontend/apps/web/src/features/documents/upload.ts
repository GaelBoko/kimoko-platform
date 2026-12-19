// Upload of the file of a block (API_SPECIFICATION.md §8.5 and §9.9, E4.7e): announce, send the
// parts to the storage with presigned URLs, complete, then wait for the verification.
import type { components, PrivateApiClient } from "@kimoko/api-private";
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";

import { ApiError, codeOf } from "../../api/client";
import { IDEMPOTENCY_HEADER, newIdempotencyKey } from "../../api/idempotency";

type Plan = components["schemas"]["UploadPlanOut"];
type State = components["schemas"]["UploadStateOut"];

export type RefusedState = "infected" | "hash_mismatch" | "rejected_type";

export type UploadStep =
  | { phase: "reading"; done: number; total: number }
  | { phase: "sending"; done: number; total: number }
  | { phase: "checking" };

/** The server verified the file and refused it: nothing is kept, sending it again is useless. */
export class FileRefused extends Error {
  constructor(readonly state: RefusedState) {
    super(`File refused: ${state}`);
  }
}

/** The network or the storage stopped the sending; `run` again resumes with the missing parts. */
export class SendingInterrupted extends Error {}

/** The verification has not concluded yet; `run` again only asks for the state. */
export class StillChecking extends Error {}

export interface UploadOptions {
  api: PrivateApiClient;
  file: File;
  mediaType: string;
  /** SHA-256 of the whole file, lowercase hexadecimal. */
  hash: (file: File, onRead: (bytes: number) => void, signal: AbortSignal) => Promise<string>;
  /** What the file is for; the server checks its type against it. Default: the file of a block. */
  purpose?: "block_file" | "import" | "consent_proof";
  /** Pause between two questions on the verification. */
  wait?: (milliseconds: number, signal: AbortSignal) => Promise<void>;
}

// What the server accepts for a block (ingestion `UploadPurpose.BLOCK_FILE`).
const EXTENSIONS: Record<string, string> = {
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  tif: "image/tiff",
  tiff: "image/tiff",
  webp: "image/webp",
  pdf: "application/pdf",
  wav: "audio/wav",
  flac: "audio/flac",
  mp3: "audio/mpeg",
  ogg: "audio/ogg",
  webm: "audio/webm",
  m4a: "audio/mp4",
};

export const ACCEPTED_FILES = Object.keys(EXTENSIONS)
  .map((extension) => `.${extension}`)
  .join(",");

// Proof of a consent (ingestion `UploadPurpose.CONSENT_PROOF`).
export const PROOF_FILES = ".pdf,.jpg,.jpeg,.png";

/**
 * Type to announce. The extension comes first because browsers name audio types differently
 * from one system to another; the server decides on the real content anyway.
 */
export function mediaTypeOf(file: File): string {
  const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
  return EXTENSIONS[extension] ?? (file.type || "application/octet-stream");
}

export function blockTypeOf(mediaType: string): "image" | "audio" | "pdf" {
  if (mediaType.startsWith("image/")) return "image";
  return mediaType.startsWith("audio/") ? "audio" : "pdf";
}

// Small enough for the screen to stay responsive between two slices on a slow phone.
const READ_SLICE = 512 * 1024;

const bytesOf = (blob: Blob) =>
  new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error as Error);
    reader.readAsArrayBuffer(blob);
  });

/**
 * SHA-256 computed slice by slice: WebCrypto would need the whole file in memory, and a file
 * can weigh 500 MiB (API_SPECIFICATION.md §9.9), more than many phones can hold.
 */
export async function sha256Of(
  file: File,
  onRead: (bytes: number) => void,
  signal: AbortSignal,
): Promise<string> {
  const hash = sha256.create();
  for (let start = 0; start < file.size; start += READ_SLICE) {
    signal.throwIfAborted();
    const slice = await bytesOf(file.slice(start, start + READ_SLICE));
    hash.update(new Uint8Array(slice));
    onRead(Math.min(start + READ_SLICE, file.size));
  }
  signal.throwIfAborted();
  return bytesToHex(hash.digest());
}

const SEND_ROUNDS = 3;
const CHECK_ATTEMPTS = 40;

const pause = (milliseconds: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const abort = () => {
      clearTimeout(timer);
      reject(signal.reason as Error);
    };
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", abort);
      resolve();
    }, milliseconds);
    signal.addEventListener("abort", abort, { once: true });
  });

/**
 * One file to upload. The returned `run` remembers how far it went: calling it again after a
 * failure resumes instead of starting over (H-24), under the same `Idempotency-Key`.
 */
export function fileUpload({
  api,
  file,
  mediaType,
  hash,
  purpose = "block_file",
  wait = pause,
}: UploadOptions) {
  const key = newIdempotencyKey();
  let digest: string | null = null;
  let plan: Plan | null = null;
  let completed = false;

  const refused = (response: Response, error: unknown) =>
    new ApiError(response.status, codeOf(error));
  const sizeOf = (partSize: number, number: number) =>
    Math.min(partSize, file.size - (number - 1) * partSize);

  async function announce(signal: AbortSignal): Promise<Plan> {
    const { data, error, response } = await api.POST("/api/v1/uploads", {
      params: { header: { [IDEMPOTENCY_HEADER]: key } },
      body: {
        filename: file.name,
        media_type: mediaType,
        size_bytes: file.size,
        sha256: digest ?? "",
        purpose,
      },
      signal,
    });
    if (data === undefined) throw refused(response, error);
    return data;
  }

  /** New URLs, for the parts the storage does not hold yet (API-09). */
  async function refresh(uploadId: string, signal: AbortSignal): Promise<Plan> {
    const { data, error, response } = await api.POST("/api/v1/uploads/{upload_id}/parts:refresh", {
      params: { path: { upload_id: uploadId } },
      signal,
    });
    if (data === undefined) throw refused(response, error);
    return data;
  }

  /** Sends the parts of the plan; false as soon as one does not arrive. */
  async function send(
    current: Plan,
    onStep: (step: UploadStep) => void,
    signal: AbortSignal,
  ): Promise<boolean> {
    // What the plan does not list is already stored.
    let done = current.parts.reduce(
      (rest, part) => rest - sizeOf(current.part_size, part.part_number),
      file.size,
    );
    onStep({ phase: "sending", done, total: file.size });
    for (const part of current.parts) {
      const start = (part.part_number - 1) * current.part_size;
      try {
        // Presigned URL: no token and no header of ours.
        const answer = await fetch(part.url, {
          method: "PUT",
          body: file.slice(start, start + current.part_size),
          signal,
        });
        if (!answer.ok) return false;
      } catch (error) {
        if (signal.aborted) throw error;
        return false;
      }
      done += sizeOf(current.part_size, part.part_number);
      onStep({ phase: "sending", done, total: file.size });
    }
    return true;
  }

  async function transfer(onStep: (step: UploadStep) => void, signal: AbortSignal) {
    let current: Plan;
    if (plan === null) {
      current = plan = await announce(signal);
    } else {
      current = await refresh(plan.upload_id, signal);
    }
    for (let round = 1; ; round += 1) {
      if (await send(current, onStep, signal)) {
        const { data, error, response } = await api.POST("/api/v1/uploads/{upload_id}/complete", {
          params: { path: { upload_id: current.upload_id } },
          signal,
        });
        if (data !== undefined) return;
        if (codeOf(error) !== "UPLOAD_INCOMPLETE") throw refused(response, error);
      }
      if (round === SEND_ROUNDS) throw new SendingInterrupted();
      current = await refresh(current.upload_id, signal);
    }
  }

  async function verdict(uploadId: string, signal: AbortSignal): Promise<State> {
    for (let attempt = 1; attempt <= CHECK_ATTEMPTS; attempt += 1) {
      const { data, error, response } = await api.GET("/api/v1/uploads/{upload_id}", {
        params: { path: { upload_id: uploadId } },
        signal,
      });
      if (data === undefined) throw refused(response, error);
      if (data.scan_state !== "pending" && data.scan_state !== "scanning") return data;
      await wait(Math.min(1000 * attempt, 5000), signal);
    }
    throw new StillChecking();
  }

  return {
    async run(
      onStep: (step: UploadStep) => void,
      signal: AbortSignal,
    ): Promise<{ fileId: string }> {
      if (digest === null) {
        onStep({ phase: "reading", done: 0, total: file.size });
        digest = await hash(
          file,
          (done) => onStep({ phase: "reading", done, total: file.size }),
          signal,
        );
      }
      if (!completed) {
        await transfer(onStep, signal);
        completed = true;
      }
      onStep({ phase: "checking" });
      const state = await verdict((plan as Plan).upload_id, signal);
      if (state.scan_state !== "clean" || state.file_id === null) {
        throw new FileRefused(state.scan_state as RefusedState);
      }
      return { fileId: state.file_id };
    },
  };
}
