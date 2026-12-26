import { defineConfig } from "vitest/config";

export default defineConfig({
  // `@kimoko/ui` declares React 18 for the PWA: the portal renders it with its own React.
  resolve: { dedupe: ["react", "react-dom"] },
  // tsconfig keeps JSX for Next; the tests need it compiled.
  esbuild: { jsx: "automatic" },
  test: { include: ["tests/**/*.test.{ts,tsx}"], maxWorkers: 4, testTimeout: 15_000 },
});
