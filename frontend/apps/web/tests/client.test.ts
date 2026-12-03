import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, createApiClient, shouldRetry } from "../src/api/client";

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
