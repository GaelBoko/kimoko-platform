// `Intl.DateTimeFormat` is costly to build (about 15 ms on a slow phone): one per language and
// option set, shared by every row of a list instead of two per row on every render.
const cache = new Map<string, Intl.DateTimeFormat>();

export function dateFormat(
  language: string,
  options: Intl.DateTimeFormatOptions,
): Intl.DateTimeFormat {
  const key = `${language}|${JSON.stringify(options)}`;
  let format = cache.get(key);
  if (format === undefined) {
    format = new Intl.DateTimeFormat(language, options);
    cache.set(key, format);
  }
  return format;
}

/**
 * The first `Intl.DateTimeFormat` of a page loads the locale data: about 80 ms on a phone,
 * all of it inside the first list. Paid here, while the page waits for the network, it leaves
 * the render of "Mes documents" (LCP).
 */
export function warmDateFormat(language: string): void {
  setTimeout(() => {
    dateFormat(language, { day: "2-digit", month: "short", year: "numeric" }).formatToParts(
      new Date(),
    );
    dateFormat(language, { dateStyle: "long" }).format(new Date());
  }, 0);
}
