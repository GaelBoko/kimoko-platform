import { defaultLanguage, resources } from "@kimoko/i18n";

// Server-side catalogue for the portal (H-16): French only until languages can be chosen.
export const messages = resources[defaultLanguage].translation;
export const language = defaultLanguage;

/** Replaces the `{{name}}` marks of a catalogue text. */
export function fill(text: string, values: Record<string, string | number>): string {
  return text.replace(/\{\{(\w+)\}\}/g, (mark, name: string) => String(values[name] ?? mark));
}
