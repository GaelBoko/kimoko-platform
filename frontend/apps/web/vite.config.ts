import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { defineConfig } from "vitest/config";

import { preloadFonts } from "./preloadFonts";
import { pwaOptions } from "./pwa";

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    preloadFonts(/assets\/texte-600-latin-.*\.woff2$/),
    VitePWA(pwaOptions),
  ],
  build: { sourcemap: false },
  test: {
    environment: "jsdom",
    // One worker per core (20 here) overloads jsdom: screen tests then time out at random.
    maxWorkers: 4,
    // Screen tests exceed 5 s on a loaded machine.
    testTimeout: 15_000,
    css: { include: [/theme\.css/] },
    include: ["tests/**/*.test.{ts,tsx}", "src/**/*.test.{ts,tsx}"],
  },
});
