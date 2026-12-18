# RCT-E7-06 — Revue d'un import et rejet

| | |
|---|---|
| Tâche | E7.3b |
| Version minimale | `main` après fusion d'E7.3b |
| Durée | ~30 min |
| Règles vérifiées | R12, R13, DOM-10, INV-1, INV-5, INV-6, INV-12, API-03, API-10, H-39, ADR 0050 |

## Objectif

Vérifier, par l'API, que le créateur d'un import règle page par page le titre, la date et la sensibilité, les marque vérifiées, ou abandonne l'import ; que `sacred` est refusé ; que personne d'autre ne peut écrire.

## Prérequis

Ceux de RCT-E7-05, avec un import de Ben arrivé à `awaiting_review` (au moins 2 pages). Jetons : Ben (créateur), Cleo avec second facteur (archiviste), Ada (autre auteur), Dan (administrateur), Eve (visiteur). Chemins sous `/api/v1`, avec `X-Organization-Id`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `GET /imports/{id}/pages` | Chaque page porte un `etag` ; `reviewed = false`. | | |
| 2 | Ben : `PATCH /imports/{id}/pages/1` `{title, date:{start:"1958-03-01", precision:"month"}, sensitivity:"personal_data"}` avec `If-Match` = `etag` | 200 ; valeurs prises en compte, `title_is_default = false`, nouvel `etag` (aussi en en-tête). | | |
| 3 | Même requête sans `If-Match`, puis avec l'ancien `etag` | 428, puis 412 `VERSION_CONFLICT` avec `server_version`. | | |
| 4 | `PATCH` `{"sensitivity":"sacred"}` | 422, champ `sensitivity`, code `SACRED_NOT_ALLOWED` ; rien n'a changé. | | |
| 5 | `PATCH` avec une date de fin avant le début, `precision:"day"` sans début, un titre de plus de 500 caractères | 422 à chaque fois. | | |
| 6 | `PATCH` `{"title":null,"date":null}` | Titre par défaut « {titre du document} — page 1 », page non datée. | | |
| 7 | Ben : `POST /imports/{id}/pages/1:review`, deux fois | 200, `reviewed = true` ; la seconde fois sans effet. | | |
| 8 | Ben : `PATCH` qui change le titre de la page 1 | `reviewed = false` (H-39). Un `PATCH` identique à l'état courant laisse `reviewed`. | | |
| 9 | Ben : `PATCH` ou `:review` sur la page 99 | 404. | | |
| 10 | Cleo : `GET /imports/{id}/pages` | 200 (lecture). | | |
| 11 | Cleo : `PATCH`, `:review`, `reject` | 403 `FORBIDDEN_ACTION`. | | |
| 12 | Ada, puis un membre d'une autre organisation : `PATCH`, `:review`, `reject` | 404 (INV-5). Dan et Eve : 403. | | |
| 13 | Un import encore en `converting` : `PATCH`, `:review`, `reject` | 409 `IMPORT_NOT_REVIEWABLE`. | | |
| 14 | Ben : `POST /imports/{id}/reject` (avec `Idempotency-Key`) | 200, `state = rejected`, `archived_pages = 0`. Rejouer avec la même clé : même réponse. Sans clé, un second rejet : 409. | | |
| 15 | Après le rejet : *Mes documents* | Le document reste « en construction », sans page ; aucune page n'a été créée (INV-1). | | |
| 16 | Après le rejet : `POST /imports` `{file_id, document_id}` sur ce document | 202 (R13 : l'import terminé ne bloque plus). `PATCH` ou `:review` sur l'import rejeté : 409. | | |
| 17 | Journal | `IMPORT_PAGE_EDITED` (noms de champs seulement), `IMPORT_PAGE_REVIEWED` (une fois par page malgré le rejeu), `IMPORT_REJECTED` ; aucun titre ni date (INV-6). | | |
| 18 | `make audit-verify` | Chaînes intactes. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 17/12/2026 | task/E7.3b-import-review | non jouée | Écrite avec la tâche ; couverte par `test_import_review_api.py`. |
