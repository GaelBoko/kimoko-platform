"use client";

import { type ReactNode, useState } from "react";

import { Button, type ButtonProps } from "./Button";

/** Copies a text and says so. Its words come as properties: a page that uses it does not send the
 * whole catalogue to the browser. */
export function CopyButton({
  value,
  copied,
  failed,
  variant,
  children,
}: {
  value: string;
  copied: string;
  failed: string;
  variant?: ButtonProps["variant"];
  children: ReactNode;
}) {
  const [outcome, setOutcome] = useState<string | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setOutcome(copied);
    } catch {
      setOutcome(failed);
    }
  };
  return (
    <>
      <Button variant={variant} onClick={() => void copy()}>
        {children}
      </Button>
      <span role="status">{outcome}</span>
    </>
  );
}
