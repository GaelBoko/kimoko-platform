import { describe, expect, it } from "vitest";

import { oidcConfig } from "../src/auth/config";

const app = {
  protocol: "https:",
  host: "app.kimoko.localhost",
  origin: "https://app.kimoko.localhost",
};

describe("oidcConfig", () => {
  it("derives the identity service from the application address", () => {
    expect(oidcConfig(app)).toEqual({
      authority: "https://auth.kimoko.localhost/realms/kimoko",
      clientId: "kimoko-web",
      redirectUri: "https://app.kimoko.localhost/auth/callback",
      postLogoutRedirectUri: "https://app.kimoko.localhost/",
    });
  });

  it("keeps a non-standard port", () => {
    const local = {
      protocol: "https:",
      host: "app.example.org:8443",
      origin: "https://app.example.org:8443",
    };
    expect(oidcConfig(local).authority).toBe("https://auth.example.org:8443/realms/kimoko");
  });

  it("prefers the build override", () => {
    expect(oidcConfig(app, " https://id.example.org/realms/kimoko ").authority).toBe(
      "https://id.example.org/realms/kimoko",
    );
  });

  it("refuses to guess when the host does not follow the convention", () => {
    const other = { protocol: "http:", host: "localhost:5173", origin: "http://localhost:5173" };
    expect(() => oidcConfig(other)).toThrow(/VITE_OIDC_AUTHORITY/);
    expect(oidcConfig(other, "https://auth.kimoko.localhost/realms/kimoko").redirectUri).toBe(
      "http://localhost:5173/auth/callback",
    );
  });
});
