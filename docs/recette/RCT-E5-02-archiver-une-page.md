# RCT-E5-02 — Archiver et sceller une page (P3)

| | |
|---|---|
| Tâche | E5.4c ; relecture du sceau (E5.9) |
| Version minimale | `epic/E5-archiving` après fusion d'E5.4c ; image `api` reconstruite (WeasyPrint, veraPDF) |
| Durée | ~25 min |
| Règles vérifiées | R5, INV-1, INV-2, INV-6, INV-11, ADR 0031, 0033, 0035 |

## Objectif

Archiver une page avec le jeton de l'aperçu : elle reçoit son numéro, son sceau, son entrée de journal et son événement, et ne peut plus changer.

## Prérequis

[RCT-E5-01](RCT-E5-01-apercu-d-archivage.md) jouée : `API`, `ORG`, `TOKEN_A` (auteur), `TOKEN_B` (autre membre), `DOC`, une page `PAGE` qui passe les huit contrôles et le `archive_token` de son aperçu (`ARCHIVE_TOKEN`).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `POST $API/pages/$PAGE/archive` avec `TOKEN_A`, `{"archive_token": "$ARCHIVE_TOKEN"}` (sans `confirm`) | `422 ARCHIVE_CONFIRMATION_REQUIRED`. | | |
| 2 | Même appel avec `"confirm": true`, sans `Idempotency-Key` | `428`. | | |
| 3 | Même appel avec `"confirm": true` et `Idempotency-Key: k1` | `200` ; `state: archived`, `number: 1`, `seal.sealed_hash` de 64 caractères, `citation.text` « <document>, page 1, archivée le <date> », `document_state: archived`. | | |
| 4 | Rejouer l'étape 3 (même clé `k1`) | Même réponse `200`, à l'identique. | | |
| 5 | Rejouer avec une autre clé `k2` | `409 PAGE_SEALED`. | | |
| 6 | `PATCH` du titre, ajout ou suppression d'un bloc de `PAGE` | `409 PAGE_SEALED` à chaque fois. | | |
| 7 | Créer une 2e page, aperçu, archivage | `number: 2`. | | |
| 8 | Créer une 3e page, aperçu, puis ajouter un bloc, puis archiver avec le jeton | `409 ARCHIVE_TOKEN_STALE` ; refaire l'aperçu, le nouveau jeton passe (`number: 3`). | | |
| 9 | Archiver une page avec le jeton d'une autre page, ou celui d'un autre membre | `409 ARCHIVE_TOKEN_INVALID`. | | |
| 10 | Archiver avec `TOKEN_B` | `404`. | | |
| 11 | Journal de l'organisation | Une entrée `PAGE_ARCHIVED` par page archivée, sans titre ni texte ; `make audit-verify` : chaîne intacte. | | |
| 12 | `GET $API/pages/$PAGE` avec `TOKEN_A` | `seal` et `citation` identiques à la réponse de l'étape 3 ; `can.archive: false`. | | |
| 13 | `GET` d'une page encore en construction, par son auteur puis par un contributeur invité | `seal: null`, `citation: null` ; `can.archive` vaut `true` pour l'auteur, `false` pour l'invité (H-08), qui garde `can.edit: true`. | | |

## Remise en état

Les aperçus et les pièces de `working` restent jusqu'à E5.7. `make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 09/12/2026 | `task/E5.4c-archive-endpoint` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/archiving/test_archive_api.py` et les jumeaux INV-1, INV-2, INV-7 |
