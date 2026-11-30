// ESLint configuration shared by every frontend package (CLAUDE.md §9.3).
import js from "@eslint/js";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  {
    ignores: [
      "**/dist/**",
      "**/.next/**",
      "**/node_modules/**",
      "**/coverage/**",
      "**/next-env.d.ts",
      // Generated from contracts/ (never edited by hand, CLAUDE.md §6)
      "packages/api-*/src/schema.d.ts",
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.strict,
  {
    files: ["**/*.{ts,tsx}"],
    plugins: { "react-hooks": reactHooks, "jsx-a11y": jsxA11y },
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    rules: {
      ...reactHooks.configs.recommended.rules,
      ...jsxA11y.flatConfigs.recommended.rules,
      "@typescript-eslint/no-explicit-any": "error",
    },
  },
  {
    // portal-isolation (ARCHITECTURE.md §5.3): the portal only calls the public API.
    files: ["apps/portal/**/*.{ts,tsx,js,jsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["@kimoko/api-private", "@kimoko/api-private/*", "**/api-private/**"],
              message:
                "Le portail n'appelle que l'API publique (INV-3, ADR 0003) : utiliser @kimoko/api-public.",
            },
          ],
        },
      ],
    },
  },
);
