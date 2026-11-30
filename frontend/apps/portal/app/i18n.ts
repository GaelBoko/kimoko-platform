import { defaultLanguage, resources } from "@kimoko/i18n";

// Server-side catalogue for the portal (H-16). Language negotiation arrives with E11.
export const messages = resources[defaultLanguage].translation;
export const language = defaultLanguage;
