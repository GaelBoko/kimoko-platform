import { buttonVariants } from "@kimoko/ui/button";

import { messages } from "../app/i18n";
import type { Failure } from "../lib/api";

/** A whole screen that says what happened and what to do next. */
export function Notice({
  kind,
  href,
  action,
}: {
  kind: Failure;
  href: string;
  action?: string | undefined;
}) {
  const { errors, publications } = messages.portal;
  const labels: Record<Failure, string> = {
    notFound: errors.notFound.action,
    staleList: publications.first,
    rateLimited: errors.retry,
    unavailable: errors.retry,
  };
  return (
    <div className="notice">
      {/* The page answers 200 (App Router): an outage must not be indexed. */}
      <meta name="robots" content="noindex" />
      <h1>{errors[kind].title}</h1>
      <p>{errors[kind].text}</p>
      <a className={buttonVariants({ variant: "primary" })} href={href}>
        {action ?? labels[kind]}
      </a>
    </div>
  );
}
