import { defaultLanguage, french } from "@kimoko/i18n";
import i18next from "i18next";
import { initReactI18next } from "react-i18next";

// H-16: French by default. The English catalogue (17 kB compressed) is not loaded while no screen
// offers the choice; the switch will load it on demand.
void i18next.use(initReactI18next).init({
  resources: { [defaultLanguage]: french },
  lng: defaultLanguage,
  fallbackLng: defaultLanguage,
  interpolation: { escapeValue: false },
});

export default i18next;
