// Decision to lift a doubt (INV-11: a human decides, with a reason).
import type { ComponentProps } from "react";
import { useTranslation } from "react-i18next";

import { ReasonDialog } from "./ReasonDialog";

export function OverrideDialog({
  rule,
  target,
  ...dialog
}: Omit<ComponentProps<typeof ReasonDialog>, "texts"> & { rule: string; target: string }) {
  const { t } = useTranslation();
  const base = "publication.checks.override";
  return (
    <ReasonDialog
      {...dialog}
      texts={{
        title: t(`${base}.title`, { rule, target }),
        body: t(`${base}.body`),
        reason: {
          label: t(`${base}.reason`),
          help: t(`${base}.reasonHelp`),
          placeholder: t(`${base}.reasonPlaceholder`),
          length: t(`${base}.errors.length`),
        },
        submit: t(`${base}.submit`),
        offline: t("publication.offline"),
      }}
    />
  );
}
