# RCT-E7-01 — Tables d'import

| | |
|---|---|
| Tâche | E7.1 |
| Version minimale | `main` après fusion d'E7.1 |
| Durée | ~15 min |
| Règles vérifiées | R10, R13, INV-1, INV-5, INV-10, ADR 0047 |

## Objectif

Vérifier, sans endpoint (ils viennent en E7.3), que la base garde la machine à états d'un import, refuse un import sur un document scellé, n'en admet qu'un en cours par document et fige les métadonnées d'une page hors de la revue.

## Prérequis

`make dev` démarré, `make migrate` passé (`alembic -n private current` : `e7_1_private_import`), `make seed` fait. Un terminal `psql` sur `kimoko_private` avec le rôle **`app_rw`** (jamais le propriétaire) ; en début de transaction, `SET LOCAL app.current_org_id = '<id de l'organisation>'` et `SET LOCAL app.current_user_id = '<id d'un membre>'`. Chaque étape se joue dans une transaction qu'on annule (`ROLLBACK`). Un document de l'organisation, non scellé, et un fichier de rôle `import_original`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `\d app.imported_file` | Type `import_state` à 8 valeurs dont `accepting` ; index `uq_imported_file_active_document` (partiel) ; pas de contrainte `UNIQUE (document_id)`. | | |
| 2 | Insérer un import `uploaded` sur le document et le fichier original | Une ligne. | | |
| 3 | Insérer un second import sur le même document | Refus `uq_imported_file_active_document`. | | |
| 4 | Passer le premier à `scanning`, puis à `failed` sans `error_code` ; recommencer avec `error_code = 'x'` | Refus `ck_imported_file_failed`, puis accepté. | | |
| 5 | Insérer alors un second import sur le même document | Accepté (R13 : l'import précédent est terminé). | | |
| 6 | Sur l'import `failed`, `UPDATE … SET unsourced_accepted = true` | Refus `import_terminal` : la ligne est figée. | | |
| 7 | Passer un import `uploaded` directement à `accepting` | Refus `import_transition_invalid`. | | |
| 8 | Créer un import sur un document **scellé** | Refus `import_document_invalid` (INV-10). | | |
| 9 | Créer un import dont l'original est un fichier de rôle `block_file` | Refus `import_file_invalid`. | | |
| 10 | `UPDATE app.imported_file SET document_id = … ` ; `DELETE FROM app.imported_file` | `permission denied` pour les deux. | | |
| 11 | Import en `converting` : insérer un aperçu de page (fichiers `import_rendition` et `thumbnail`) | Une ligne. Un aperçu avec un fichier d'un autre rôle : refus `import_file_invalid`. | | |
| 12 | Modifier le titre de cet aperçu (import encore `converting`) | Refus `import_not_reviewable`. | | |
| 13 | Passer l'import à `awaiting_review` (avec représentation, moteur, nombre de pages), puis modifier le titre, la date et la sensibilité de l'aperçu | Accepté. Dates incohérentes : refus `ck_import_page_preview_dates`. | | |
| 14 | Passer l'import à `accepting`, puis modifier le titre | Refus `import_not_reviewable`. | | |
| 15 | Toujours en `accepting` : renseigner `created_page_id` ; le renseigner par une autre page | Accepté, puis refus `import_not_reviewable`. | | |
| 16 | Sous le contexte d'une **autre** organisation : `SELECT` sur les deux tables | Aucune ligne (INV-5). | | |
| 17 | Comparer la page archivée du document (`sealed_hash`, état) avant et après | Identiques (INV-1). | | |
| 18 | `make audit-verify` | Chaînes intactes (E7.1 n'écrit pas dans le journal). | | |

Les 64 couples d'états, les rôles de fichiers et l'isolation sont couverts par `tests/integration/archiving/test_import_tables.py` et `tests/security/test_rls_tenant_tables.py` ; cette fiche donne un coup d'œil humain sur la base réelle.

## Remise en état

`ROLLBACK` de chaque transaction. Si des lignes ont été validées par erreur : `make reset-dev`.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
