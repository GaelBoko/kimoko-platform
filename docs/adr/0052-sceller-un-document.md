# 0052 — Sceller un document : ordre des contrôles, import en cours, verrou à l'insertion

- Statut : proposé
- Date : 18/12/2026
- Tâche : E8.1
- Règles concernées : R8, R9, DOM-06, DOM-09, INV-9, INV-10, DB-23 ; complète l'ADR [0051](0051-acceptation-d-un-import.md)

## Contexte

`POST /documents/{id}/seal` ferme un document pour toujours. Le pack fixe les erreurs mais pas leur ordre, ni le cas d'un import en cours, ni la course entre un scellement et un `INSERT` direct en SQL. Gael a validé les recommandations le 18/12/2026.

## Décision

1. **Ordre.** Après `404` (document illisible), `403` (`document.seal`) et `409 DOCUMENT_SEALED` : confirmation « SCELLER {slug} » (`422`), import en cours (`409 IMPORT_IN_PROGRESS`), brouillons (`409 DRAFT_PAGES_REMAIN`), aucune page archivée (`409 NO_ARCHIVED_PAGE`). Le texte est comparé après suppression des espaces de bord, sans tolérance de casse.
2. **Import en cours.** Un document dont un import n'est pas terminé (`uploaded` à `accepting`) ne se scelle pas : sans cela, l'acceptation échouerait page par page en `DOCUMENT_SEALED` (ADR 0051, point 7). Le contrôle vit dans `archiving` (`DocumentSealService`), qui connaît la table des imports ; `documents` fournit le verrou, la lecture et l'écriture par sa façade (`lock_for_seal`, `seal_state`, `mark_document_sealed`).
3. **Page retirée.** Une page `withdrawn` compte comme archivée pour DOM-06 : elle l'a été (R8, H-02).
4. **INV-9.** `draft_page_ids` ne nomme que les brouillons que l'appelant peut lire ; la décision de refuser tient compte de tous, y compris ceux d'un invité que l'appelant ne voit pas.
5. **Base.** `trg_a_document_sealed` (BEFORE UPDATE sur `document`) refuse le passage à scellé avec un brouillon ou sans page archivée/retirée, et toute modification d'un document scellé hors `internal_visibility` et `updated_at` (DB-23, comparaison de `to_jsonb`, donc sans oubli si une colonne s'ajoute). Aucune colonne de `document` ne peut être oubliée : elle est gelée par défaut.
6. **Course avec une insertion.** `check_page_insert` prend un `FOR SHARE` sur la ligne du document avant de lire `sealed_at` : un `INSERT` direct qui croise un scellement attend sa fin, puis voit le document scellé (INV-10 par construction). Les services tiennent déjà le verrou du document. 🟡 Si ce verrou pesait sur l'écriture de pages, il serait remplacé par une contrainte différée.
7. **Détail du document.** `can.seal` : document `archived` et droit `document.seal`. Les brouillons ne sont pas dans ce calcul (l'appelant peut ne pas tous les voir).
8. **Tests.** Les tests qui scellaient un document vide par SQL passent par `tests/fixtures/sealed_documents.py` (une page archivée, puis le scellement) ; aucun test d'invariant ou de sécurité n'est modifié.

## Options écartées

- **Contrôler les imports par un trigger** : exige une migration et lie `documents` à une table d'`archiving`.
- **Ne compter que les pages `archived`** : un document dont l'unique page est retirée ne pourrait plus se sceller alors qu'il l'a été.
- **Lister tous les brouillons** : révélerait à l'administrateur d'un fonds institutionnel les brouillons d'un invité (INV-9).

## Conséquences (code, données, migration, réversibilité)

- Migration `e8_1_private_document_seal` (deux fonctions, un trigger), réversible. Aucune colonne.
- Un document déjà scellé en base avant la migration n'est pas touché (le trigger ne joue qu'aux mises à jour).
- Aucun déscellement n'existe, ni en API ni en base.
