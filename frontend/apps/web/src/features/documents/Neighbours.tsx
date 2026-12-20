// « Suite de » and « Suivi par »: the neighbours of a document in a chain of continuations
// (DOM-02, E8.4). Only the ones the reader may read are listed; several may follow one document.
import type { components } from "@kimoko/api-private";
import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

type Ref = components["schemas"]["DocumentRefOut"];

interface NeighboursProps {
  continues: Ref | null;
  followedBy: Ref[];
}

export function Neighbours({ continues, followedBy }: NeighboursProps) {
  const { t } = useTranslation();
  if (continues === null && followedBy.length === 0) return null;
  const link = (ref: Ref) => (
    <Link to="/documents/$documentId" params={{ documentId: ref.id }}>
      {ref.title}
    </Link>
  );
  return (
    <div className="document-neighbours">
      {continues !== null && (
        <section aria-labelledby="continues-title">
          <h2 id="continues-title">{t("documents.continues.title")}</h2>
          <p>{link(continues)}</p>
        </section>
      )}
      {followedBy.length > 0 && (
        <section aria-labelledby="followed-title">
          <h2 id="followed-title">{t("documents.followedBy.title")}</h2>
          <ul>
            {followedBy.map((ref) => (
              <li key={ref.id}>{link(ref)}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
