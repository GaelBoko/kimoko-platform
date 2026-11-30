// Interface catalogues (H-16): French by default, English second. No UI text is hard-coded.
import en from "../locales/en.json";
import fr from "../locales/fr.json";

export const defaultLanguage = "fr";
export const supportedLanguages = ["fr", "en"] as const;
export type Language = (typeof supportedLanguages)[number];

export type Catalogue = typeof fr;

export const resources: Record<Language, { translation: Catalogue }> = {
  fr: { translation: fr },
  en: { translation: en },
};
