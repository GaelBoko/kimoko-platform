import { defaultLanguage, resources } from "@kimoko/i18n";
import i18next from "i18next";
import { initReactI18next } from "react-i18next";

// H-16: French by default; the language switch arrives with the first screens.
void i18next.use(initReactI18next).init({
  resources,
  lng: defaultLanguage,
  fallbackLng: defaultLanguage,
  interpolation: { escapeValue: false },
});

export default i18next;
