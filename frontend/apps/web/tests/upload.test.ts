import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "../src/api/client";
import {
  FileRefused,
  fileUpload,
  SendingInterrupted,
  StillChecking,
  type UploadStep,
} from "../src/features/documents/upload";
import { json, resetBetweenTests } from "./support";

resetBetweenTests();

const PART_SIZE = 4;
const STORAGE = "https://files.test/part-";

const planOf = (numbers: number[]) => ({
  upload_id: "upload-1",
  part_size: PART_SIZE,
  parts: numbers.map((number) => ({ part_number: number, url: `${STORAGE}${number}` })),
  expires_at: "2026-12-07T12:00:00Z",
  upload_expires_at: "2026-12-08T12:00:00Z",
});

const stateOf = (scan_state: string) => ({
  upload_id: "upload-1",
  scan_state,
  file_id: scan_state === "clean" ? "file-1" : null,
  media_type: "image/png",
});

// jsdom's Blob has no `text()`.
const textOf = (blob: Blob) =>
  new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.readAsText(blob);
  });

interface Server {
  /** Parts that fail, each once per occurrence of their number. */
  failing?: number[];
  states?: string[];
}

/** Fake API and storage; `calls` records what was asked, `stored` the bytes of each part. */
function backend({ failing = [], states = ["clean"] }: Server = {}) {
  const calls: string[] = [];
  const keys: (string | null)[] = [];
  const stored = new Map<number, string>();
  const fetch = vi.fn(async (input: Request | string, init?: RequestInit) => {
    if (typeof input === "string") {
      const number = Number(input.slice(STORAGE.length));
      calls.push(`PUT ${number}`);
      const index = failing.indexOf(number);
      if (index >= 0) {
        failing.splice(index, 1);
        return new Response(null, { status: 500 });
      }
      stored.set(number, await textOf(init?.body as Blob));
      return new Response(null);
    }
    const path = new URL(input.url).pathname.replace("/api/v1/uploads", "");
    calls.push(`${input.method} ${path || "/"}`);
    if (path === "") {
      keys.push(input.headers.get("Idempotency-Key"));
      return json(planOf([1, 2, 3]), 201);
    }
    if (path.endsWith("parts:refresh")) {
      return json(planOf([1, 2, 3].filter((number) => !stored.has(number))));
    }
    if (path.endsWith("complete")) return json(stateOf("pending"), 202);
    return json(stateOf(states.length > 1 ? (states.shift() as string) : (states[0] as string)));
  });
  vi.stubGlobal("fetch", fetch);
  return { calls, keys, stored };
}

function upload(hash = vi.fn().mockResolvedValue("a".repeat(64))) {
  const api = createApiClient(
    {
      accessToken: () => "token",
      organizationId: () => "org",
      onUnauthenticated: () => undefined,
      onSecondFactorRequired: () => undefined,
    },
    "https://app.test",
  );
  const task = fileUpload({
    api,
    file: new File(["abcdefghij"], "photo.png", { type: "image/png" }),
    mediaType: "image/png",
    hash,
    wait: () => Promise.resolve(),
  });
  const steps: UploadStep[] = [];
  const run = () => task.run((step) => steps.push(step), new AbortController().signal);
  return { run, steps, hash };
}

describe("file upload", () => {
  it("cuts the file in parts, completes and waits for the verification", async () => {
    const server = backend({ states: ["pending", "scanning", "clean"] });
    const { run, steps } = upload();

    await expect(run()).resolves.toEqual({ fileId: "file-1" });

    expect([...server.stored.values()]).toEqual(["abcd", "efgh", "ij"]);
    expect(server.calls).toEqual([
      "POST /",
      "PUT 1",
      "PUT 2",
      "PUT 3",
      "POST /upload-1/complete",
      "GET /upload-1",
      "GET /upload-1",
      "GET /upload-1",
    ]);
    expect(steps).toContainEqual({ phase: "sending", done: 10, total: 10 });
    expect(steps.at(-1)).toEqual({ phase: "checking" });
  });

  it("asks for new URLs and sends only the missing parts", async () => {
    const server = backend({ failing: [2] });

    await upload().run();

    expect(server.calls.slice(0, 6)).toEqual([
      "POST /",
      "PUT 1",
      "PUT 2",
      "POST /upload-1/parts:refresh",
      "PUT 2",
      "PUT 3",
    ]);
  });

  it("resumes after an interruption without reading or announcing again", async () => {
    const server = backend({ failing: [3, 3, 3] });
    const { run, hash } = upload();

    await expect(run()).rejects.toBeInstanceOf(SendingInterrupted);
    server.calls.length = 0;
    await expect(run()).resolves.toEqual({ fileId: "file-1" });

    expect(hash).toHaveBeenCalledTimes(1);
    expect(server.keys).toHaveLength(1);
    expect(server.calls.slice(0, 2)).toEqual(["POST /upload-1/parts:refresh", "PUT 3"]);
  });

  it.each(["infected", "hash_mismatch", "rejected_type"])("reports a %s file", async (state) => {
    backend({ states: [state] });

    await expect(upload().run()).rejects.toEqual(new FileRefused(state as "infected"));
  });

  it("only asks for the state again when the verification was slow", async () => {
    const server = backend({ states: ["scanning"] });
    const { run } = upload();

    await expect(run()).rejects.toBeInstanceOf(StillChecking);
    server.calls.length = 0;
    await expect(run()).rejects.toBeInstanceOf(StillChecking);

    expect(new Set(server.calls)).toEqual(new Set(["GET /upload-1"]));
  });
});
