import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

import { preloadFonts } from "./preloadFonts";

export default defineConfig({
  plugins: [react(), tailwindcss(), preloadFonts(/assets\/texte-600-latin-.*\.woff2$/)],
  build: { sourcemap: false },
  test: {
    environment: "jsdom",
    // Screen tests exceed 5 s on a loaded machine.
    testTimeout: 15_000,
    css: { include: [/theme\.css/] },
    include: ["tests/**/*.test.{ts,tsx}", "src/**/*.test.{ts,tsx}"],
  },
});
