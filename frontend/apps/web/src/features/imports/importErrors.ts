// `error_code` of a failed import (E7.2c) -> i18n key. Never the text of the server, never the
// content of the file. The scan codes (antivirus, hash, refused type) come with E7.3: until then
// they fall back to the generic message.
const KNOWN_CODES = [
  "macros_present",
  "encrypted",
  "unreadable",
  "unsupported",
  "timeout",
  "too_many_pages",
  "too_large",
  "multipage_tiff",
  "conversion_failed",
  "original_unavailable",
  "zip_empty",
  "zip_unsupported_entry",
  "zip_nested",
  "zip_too_many_entries",
  "zip_too_large",
  "zip_ratio",
  "zip_unsafe_path",
  "zip_symlink",
] as const;

export function importErrorKey(code: string | null): string {
  return (KNOWN_CODES as readonly string[]).includes(code ?? "")
    ? `imports.errors.${code}`
    : "imports.errors.generic";
}

export const IMPORT_ERROR_CODES = KNOWN_CODES;
