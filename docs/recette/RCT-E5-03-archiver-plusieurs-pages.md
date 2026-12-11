# RCT-E5-03 — Archiver plusieurs pages d'un coup (P3)

| | |
|---|---|
| Tâche | E5.6, E5.9 |
| Version minimale | `epic/E5-archiving` après fusion d'E5.6 ; image `api` reconstruite |
| Durée | ~20 min |
| Règles vérifiées | H-07, API-13, INV-1, INV-2, ADR 0036 |

## Objectif

Archiver un lot de pages d'un document, une transaction par page, avec arrêt au premier échec.

## Prérequis

[RCT-E5-02](RCT-E5-02-archiver-une-page.md) jouée (`API`, `ORG`, `TOKEN_A`, `TOKEN_B`, `DOC`). Quatre nouvelles pages `P1` à `P4` dans `DOC`, dans cet ordre, chacune avec le jeton de son aperçu (`J1` à `J4`, valables 15 minutes). L'appel est `POST $API/documents/$DOC/pages:archive` avec `{"items": [{"page_id": …, "archive_token": …}], "confirm": true}` et `Idempotency-Key`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Envoyer `P2` puis `P1` | `422 BULK_ORDER_INVALID` ; aucune page archivée. | | |
| 2 | Ajouter un bloc à `P2`, puis envoyer `P1`, `P2`, `P3` avec la clé `lot-0001` | `200` ; `P1` `archived`, `P2` `failed` (`ARCHIVE_TOKEN_STALE`), `P3` `not_attempted`. | | |
| 3 | Rejouer l'étape 2 (même clé) | Réponse identique, rien de plus n'est archivé. | | |
| 4 | Refaire l'aperçu de `P2` ; archiver `P2` seule (RCT-E5-02) ; puis envoyer `P2`, `P3` en lot avec ce nouveau jeton et `J3` | `200` ; les deux `archived`, numéros consécutifs (`P2` avait déjà le sien). | | |
| 5 | Envoyer `P4` avec `TOKEN_B` | `404` ou `403` ; `P4` reste en construction. | | |
| 6 | Envoyer 51 éléments | `422 VALIDATION_ERROR`. | | |
| 7 | Journal de l'organisation | Une entrée `PAGE_ARCHIVED` par page ; `make audit-verify` : chaîne intacte. | | |
| 8 | `GET $API/documents/$DOC` avec `TOKEN_A`, puis comme contributeur invité du document | `can.archive_pages` vaut `true` pour l'auteur, `false` pour l'invité (H-08). | | |
| 9 | Mettre `archiving.allow_bulk_archive` à `false` dans les paramètres de l'organisation, puis relire `DOC` avec `TOKEN_A` et envoyer `P4` en lot | `can.archive_pages: false` ; le lot répond `403 FORBIDDEN_ACTION`. `GET $API/pages/$P4` garde `can.archive: true`. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 11/12/2026 | `task/E5.6-batch-archive` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/archiving/test_bulk_archive_api.py` |
