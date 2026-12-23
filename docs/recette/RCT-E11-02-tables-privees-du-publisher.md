# RCT-E11-02 — Tables privées du publisher

| | |
|---|---|
| Tâche | E11.2a |
| Version minimale | `main` après fusion d'E11.2a |
| Durée | ~15 min |
| Règles vérifiées | R6, R17, DB-18, INV-5, H-23, ADR 0067 |

## Objectif

Vérifier, sans endpoint (le publisher arrive en E11.3), que la base privée accepte une page publiée seulement avec le numéro de la page archivée, garde l'historique de publication en ajout seul, limite les mises à jour à la fin de vie et libère un slug après retrait.

## Prérequis

`make dev` démarré, `make migrate` passé (`alembic -n private current` : `e11_2a_private_publisher`), `make seed` fait. Un terminal `psql` sur `kimoko_private` avec le rôle **`app_rw`** (jamais le propriétaire) ; en début de transaction, `SET LOCAL app.current_org_id = '<id de l'organisation>'` et `SET LOCAL app.current_user_id = '<id d'un membre>'`. Chaque étape se joue dans une transaction qu'on annule (`ROLLBACK`). Il faut un document de l'organisation avec une page `archived` (numéro connu, par exemple 1) et une demande de publication sur ce document.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `\dT app.publication_state` ; `\d app.publication_page` | Type à 4 valeurs (`published`, `suspended`, `withdrawn`, `expired`) ; trigger `trg_publication_page_number`. | | |
| 2 | Insérer une `publication` (`state` par défaut, slug `carnet`, `download_terms = 'view_only'`) sur la demande | Une ligne, `state = published`. | | |
| 3 | Insérer une `publication_page` sur la page archivée avec `public_number` = son numéro, `included_block_ids = '{}'`, `is_full_page = true`, une empreinte de 64 caractères hexadécimaux minuscules | Une ligne. | | |
| 4 | Même insertion avec un autre `public_number` | Refus `public_number_mismatch` (R6). | | |
| 5 | Même insertion sur une page `draft` du document, ou sur une page archivée d'un autre document | Refus `public_number_mismatch`. | | |
| 6 | Insérer une ligne dans `publication_history` (`event = 'PUBLISHED'`), puis `UPDATE` et `DELETE` sur cette ligne | Insertion acceptée ; `UPDATE` et `DELETE` : `permission denied` (R17). | | |
| 7 | `UPDATE app.publication SET public_slug = 'autre'` | `permission denied` : seuls `state` et `ended_at` se modifient. | | |
| 8 | Insérer une seconde publication active au slug `carnet` (autre demande) | Refus `uq_publication_active_slug`. | | |
| 9 | Passer la première à `withdrawn` sans `ended_at`, puis avec `ended_at` ; rejouer l'étape 8 | Refus `ck_publication_ended`, puis accepté ; la seconde publication est acceptée (DB-18). | | |
| 10 | `DELETE FROM app.publication` | `permission denied` (H-23 : l'historique reste). | | |
| 11 | Sous le contexte d'une **autre** organisation : `SELECT` sur les quatre tables | Aucune ligne (INV-5). | | |

Les cas limites (contrôles, RLS, propriétaire et ajout seul) sont couverts par les tests d'intégration de la migration ; cette fiche donne un coup d'œil humain sur la base réelle.

## Remise en état

`ROLLBACK` de chaque transaction. Si des lignes ont été validées par erreur : `make reset-dev`.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 23/12/2026 | task/E11.2a-publisher-tables | non jouée | Écrite avec la tâche. |
