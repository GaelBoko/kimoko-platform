// F16: the semibold text font is only asked for once the first list is drawn, so its download
// ends just before the largest paint. A preload asks for it at the start of the page. The file
// name carries a build hash: it is read from the bundle, never written by hand.
import type { Plugin } from "vite";

/** Preload tags for the bundle files whose name matches `pattern` (none in development). */
export function fontPreloadTags(fileNames: string[], pattern: RegExp) {
  return fileNames
    .filter((name) => pattern.test(name))
    .map((name) => ({
      tag: "link",
      attrs: { rel: "preload", as: "font", type: "font/woff2", crossorigin: "", href: `/${name}` },
      injectTo: "head" as const,
    }));
}

export function preloadFonts(pattern: RegExp): Plugin {
  return {
    name: "kimoko:preload-fonts",
    transformIndexHtml: {
      order: "post",
      handler: (_html, context) => fontPreloadTags(Object.keys(context.bundle ?? {}), pattern),
    },
  };
}
