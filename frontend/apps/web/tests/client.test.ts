import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient, shouldRetry } from "../src/api/client";
import { newIdempotencyKey } from "../src/api/idempotency";

function problem(status: number, code: string): Response {
  return new Response(JSON.stringify({ status, code, title: code }), {
    status,
    headers: { "content-type": "application/problem+json" },
  });
}

function hooks(token: string | null, organization: string | null) {
  return {
    accessToken: () => token,
    organizationId: () => organization,
    onUnauthenticated: vi.fn(),
    onSecondFactorRequired: vi.fn(),
  };
}

describe("createApiClient", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends the access token and the active organization", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    const client = createApiClient(hooks("t0k3n", "org-a"), "https://app.test");
    await client.GET("/api/v1/me");
    const request = fetch.mock.calls[0]?.[0] as Request;
    expect(request.url).toBe("https://app.test/api/v1/me");
    expect(request.headers.get("Authorization")).toBe("Bearer t0k3n");
    expect(request.headers.get("X-Organization-Id")).toBe("org-a");
  });

  it("keeps the organization of the call through a slow renewal", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    let organization = "org-a";
    let renewed: (token: string) => void = () => undefined;
    const client = createApiClient(
      {
        ...hooks(null, null),
        accessToken: () => new Promise<string>((resolve) => (renewed = resolve)),
        organizationId: () => organization,
      },
      "https://app.test",
    );
    const answer = client.GET("/api/v1/me");
    organization = "org-b";
    renewed("t");
    await answer;
    const request = fetch.mock.calls[0]?.[0] as Request;
    expect(request.headers.get("Authorization")).toBe("Bearer t");
    expect(request.headers.get("X-Organization-Id")).toBe("org-a");
  });

  it("keeps an organization header set by the call", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    const client = createApiClient(hooks(null, "org-a"), "https://app.test");
    await client.GET("/api/v1/organizations/{org_id}", {
      params: { path: { org_id: "org-b" }, header: { "X-Organization-Id": "org-b" } },
    });
    const request = fetch.mock.calls[0]?.[0] as Request;
    expect(request.headers.get("X-Organization-Id")).toBe("org-b");
    expect(request.headers.has("Authorization")).toBe(false);
  });

  it("reports a refused token and a missing second factor", async () => {
    const h = hooks("t", null);
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(problem(401, "UNAUTHENTICATED"))
        .mockResolvedValueOnce(problem(403, "MFA_REQUIRED"))
        .mockResolvedValueOnce(problem(403, "FORBIDDEN")),
    );
    const client = createApiClient(h, "https://app.test");
    await client.GET("/api/v1/me");
    expect(h.onUnauthenticated).toHaveBeenCalledOnce();
    const { error } = await client.GET("/api/v1/me");
    expect(error).toMatchObject({ code: "MFA_REQUIRED" });
    expect(h.onSecondFactorRequired).toHaveBeenCalledOnce();
    await client.GET("/api/v1/me");
    expect(h.onSecondFactorRequired).toHaveBeenCalledOnce();
  });
});

describe("shouldRetry", () => {
  it("retries once a network failure or a server error, never a 4xx", () => {
    expect(shouldRetry(0, new TypeError("network"))).toBe(true);
    expect(shouldRetry(0, new ApiError(503))).toBe(true);
    expect(shouldRetry(1, new ApiError(503))).toBe(false);
    expect(shouldRetry(0, new ApiError(404))).toBe(false);
  });
});

describe("Idempotency-Key", () => {
  afterEach(() => vi.unstubAllGlobals());

  const ok = () =>
    vi.fn().mockImplementation(() => Promise.resolve(new Response("{}", { status: 200 })));

  it("adds a UUIDv7 to each POST, a new one per request, never to a GET", async () => {
    const fetch = ok();
    vi.stubGlobal("fetch", fetch);
    const client = createApiClient(hooks("t", "org-a"), "https://app.test");
    await client.POST("/api/v1/audit:verify");
    await client.POST("/api/v1/audit:verify");
    await client.GET("/api/v1/me");
    const [first, second, read] = fetch.mock.calls.map((call) => call[0] as Request);
    const key = first?.headers.get("Idempotency-Key") ?? "";
    expect(key).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(second?.headers.get("Idempotency-Key")).not.toBe(key);
    expect(read?.headers.has("Idempotency-Key")).toBe(false);
  });

  it("keeps the key of the intent on every attempt", async () => {
    const fetch = ok();
    vi.stubGlobal("fetch", fetch);
    const client = createApiClient(hooks("t", null), "https://app.test");
    const key = newIdempotencyKey();
    for (let attempt = 0; attempt < 2; attempt++) {
      await client.POST("/api/v1/me/invitations/{invitation_id}:accept", {
        params: { path: { invitation_id: "inv-1" }, header: { "Idempotency-Key": key } },
      });
    }
    const keys = fetch.mock.calls.map((call) =>
      (call[0] as Request).headers.get("Idempotency-Key"),
    );
    expect(keys).toEqual([key, key]);
  });
});

describe("newIdempotencyKey", () => {
  it("is a UUIDv7 whose first 48 bits are the time in milliseconds", () => {
    const key = newIdempotencyKey(0x0193a1b2c3d4);
    expect(key.startsWith("0193a1b2-c3d4-7")).toBe(true);
    expect(newIdempotencyKey(1)).not.toBe(newIdempotencyKey(1));
  });
});
