import { describe, expect, it } from "vitest";

import { fontPreloadTags } from "../preloadFonts";

const FILES = [
  "assets/index-abc.js",
  "assets/texte-400-latin-111.woff2",
  "assets/texte-600-latin-222.woff2",
  "assets/texte-600-ext-333.woff2",
];

describe("fontPreloadTags", () => {
  it("preloads only the matching font, with the hashed name and crossorigin", () => {
    const tags = fontPreloadTags(FILES, /assets\/texte-600-latin-.*\.woff2$/);
    expect(tags).toEqual([
      {
        tag: "link",
        attrs: {
          rel: "preload",
          as: "font",
          type: "font/woff2",
          crossorigin: "",
          href: "/assets/texte-600-latin-222.woff2",
        },
        injectTo: "head",
      },
    ]);
  });

  it("adds nothing when the bundle holds no such file (development)", () => {
    expect(fontPreloadTags([], /texte-600-latin/)).toEqual([]);
  });
});
