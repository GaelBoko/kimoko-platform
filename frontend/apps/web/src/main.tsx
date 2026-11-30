import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import i18next from "./i18n";

document.title = i18next.t("app.name");

const container = document.getElementById("root");
if (container === null) {
  throw new Error("#root element is missing");
}

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
