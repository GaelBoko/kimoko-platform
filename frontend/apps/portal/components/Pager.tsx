import { buttonVariants } from "@kimoko/ui/button";

/** The rest of a list and the way back to its start, when there is one. */
export function Pager({
  next,
  first,
}: {
  next: { href: string; label: string } | null;
  first: { href: string; label: string } | null;
}) {
  if (next === null && first === null) return null;
  return (
    <p className="more">
      {next !== null && (
        <a className={buttonVariants()} href={next.href}>
          {next.label}
        </a>
      )}
      {first !== null && (
        <a className={buttonVariants({ variant: "link" })} href={first.href}>
          {first.label}
        </a>
      )}
    </p>
  );
}
