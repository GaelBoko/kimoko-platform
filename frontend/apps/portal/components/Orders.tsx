/** The orders of a list, as links: they work without JavaScript. */
export function Orders<T extends string>({
  label,
  by,
  choices,
  current,
  href,
}: {
  label: string;
  by: string;
  choices: readonly { value: T; text: string }[];
  current: T;
  href: (value: T) => string;
}) {
  return (
    <nav className="sorts" aria-label={label}>
      <span aria-hidden="true">{by}</span>
      {choices.map(({ value, text }) => (
        <a key={value} href={href(value)} aria-current={value === current ? "true" : undefined}>
          {text}
        </a>
      ))}
    </nav>
  );
}
