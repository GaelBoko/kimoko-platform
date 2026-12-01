// portal-isolation (ARCHITECTURE.md §5.3): ESLint rejects any import of the private API client.
import { ESLint } from "eslint";
import { fileURLToPath } from "node:url";
import { beforeAll, describe, expect, it } from "vitest";

const frontendRoot = fileURLToPath(new URL("../../..", import.meta.url));
const eslint = new ESLint({ cwd: frontendRoot });

async function restrictedImportErrors(code: string, filePath: string): Promise<number> {
  const [result] = await eslint.lintText(code, { filePath });
  return (result?.messages ?? []).filter((m) => m.ruleId === "no-restricted-imports").length;
}

describe("portal isolation", () => {
  // The first lint loads the whole typed ESLint configuration (several seconds on a loaded
  // machine); warm it up once so that each case keeps the default timeout.
  beforeAll(async () => {
    await eslint.lintText("export {};\n", { filePath: "apps/portal/app/page.tsx" });
  }, 60_000);

  it.each([
    'import { client } from "@kimoko/api-private";\n',
    'import type { paths } from "@kimoko/api-private/schema";\n',
    'import { x } from "../../packages/api-private/src";\n',
  ])("rejects %s in the portal", async (code) => {
    expect(await restrictedImportErrors(code, "apps/portal/app/page.tsx")).toBe(1);
  });

  it("allows the public client in the portal", async () => {
    const code = 'import { client } from "@kimoko/api-public";\n';
    expect(await restrictedImportErrors(code, "apps/portal/app/page.tsx")).toBe(0);
  });

  it("allows the private client in the private web app", async () => {
    const code = 'import { client } from "@kimoko/api-private";\n';
    expect(await restrictedImportErrors(code, "apps/web/src/main.tsx")).toBe(0);
  });
});
