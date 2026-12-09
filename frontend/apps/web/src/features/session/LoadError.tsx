// A failed read: the message and, when trying again may help (network, 5xx), the button.
import { useTranslation } from "react-i18next";

import { shouldRetry } from "../../api/client";

export function LoadError({
  error,
  messageKey,
  onRetry,
}: {
  error: unknown;
  messageKey: string;
  onRetry: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div role="alert">
      <p>{t(messageKey)}</p>
      {shouldRetry(0, error) && (
        <button type="button" onClick={onRetry}>
          {t("session.retry")}
        </button>
      )}
    </div>
  );
}
