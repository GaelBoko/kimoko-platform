import { messages } from "../app/i18n";
import { organizationPath, publicationPath } from "../lib/links";

export function Breadcrumb({
  org,
  publication,
}: {
  org: { slug: string; name: string };
  publication?: { slug: string; title: string };
}) {
  return (
    <nav className="crumbs" aria-label={messages.portal.breadcrumb}>
      <a href={organizationPath(org.slug)}>{org.name}</a>
      {publication && (
        <>
          <span aria-hidden="true">/</span>
          <a href={publicationPath(org.slug, publication.slug)}>{publication.title}</a>
        </>
      )}
    </nav>
  );
}
