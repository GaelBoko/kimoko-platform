# RCT-E10-01 — Demander la publication d'un document

| | |
|---|---|
| Tâche | E10.2a, E10.2b |
| Version minimale | `main` après fusion d'E10.2b |
| Durée | ~25 min |
| Règles vérifiées | R14, DOM-07, API-04, API-14, INV-3, INV-4, INV-5, INV-6, INV-9, INV-12 |

## Objectif

Vérifier, par l'API, qu'un auteur crée une demande de publication en brouillon, voit le périmètre résolu (pages avec leur numéro, blocs, pages exclues) et les avertissements, la modifie tant qu'elle est en brouillon, la soumet puis l'annule. Vérifier aussi que personne d'autre que l'auteur du document ne la voit (404), qu'un brouillon ou un bloc `sacred` ne peut pas être publié, et qu'aucun contenu ne sort par la liste, les avertissements ou le journal.

## Prérequis

- `make dev` et `make seed`.
- Jetons : Ben (auteur), Ada (autre auteur), Cleo (archiviste, avec second facteur), Dan (administrateur, avec second facteur) et un auteur d'une autre organisation.
- Un document « Mouyondzi » de Ben avec : page 1 archivée (deux blocs de texte sans source, dont l'un contient `canarie10`), page 2 archivée (un bloc ouvert et un bloc `sacred`), une page en construction.
- Chemins sous `/api/v1`, en-tête `X-Organization-Id`, `Idempotency-Key` sur les `POST`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `POST /publication-requests` (périmètre `document`, `public_title`) | 201, `state = draft`, en-tête `ETag`. `resolved_scope.pages` : pages 1 (`blocks: "all"`) et 2 (`blocks` : la liste sans le bloc `sacred`), `future_pages_included`. `can` = `update`, `submit`, `cancel` à vrai. | | |
| 2 | Lire `warnings` | `UNSOURCED_BLOCKS` avec `count`, `SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT` avec `count = 1`. Aucun texte de bloc. | | |
| 3 | Ben : même `POST` avec la même `Idempotency-Key` | La même réponse, aucune seconde demande. | | |
| 4 | Ben : `POST` avec la page en construction nommée dans le périmètre | 422 `SCOPE_NOT_ARCHIVED`, `page_ids` contient la page. | | |
| 5 | Ben : `POST` avec le bloc `sacred` nommé (non exclu) | 422 `SACRED_NOT_PUBLISHABLE`, `block_ids` le contient. | | |
| 6 | Ben : `POST` sans élément `document` | 422 `VALIDATION_ERROR`, champ `scope`. | | |
| 7 | Ben : `GET /publication-requests/{id}` | 200, le même périmètre résolu, `ETag`. Archiver une page de plus puis relire : elle apparaît (le périmètre est recalculé). | | |
| 8 | Ben : `PATCH` sans `If-Match`, puis avec un `If-Match` périmé | 428 `PRECONDITION_REQUIRED`, puis 412 `VERSION_CONFLICT`. | | |
| 9 | Ben : `PATCH` avec le bon `If-Match` : nouveau `public_title`, `public_description: null`, page 2 exclue | 200, nouvel `ETag`, `excluded_pages = [2]`. `public_title: null` : 422. | | |
| 10 | Ada, Cleo, Dan, l'auteur de l'autre organisation : `GET`, `PATCH`, `submit`, `cancel` sur la demande de Ben, puis `POST` sur son document | 404 à chaque fois (INV-5). Leur `GET /publication-requests` : 200, liste vide. | | |
| 11 | Ben : `POST …/{id}/submit` | 200, `awaiting_authorization`, `can` = seul `cancel`. Rejouer : 409 `PUBLICATION_INVALID_TRANSITION`. | | |
| 12 | Ben : `PATCH` après `submit` | 409 `PUBLICATION_INVALID_TRANSITION` (périmètre gelé). | | |
| 13 | Ben : `POST …/{id}/cancel`, puis rejouer | 200 `cancelled`, `resolved_scope = null`, `can` tout à faux ; rejouer : 409. | | |
| 14 | Ben : `GET /publication-requests?document_id=…&state=cancelled&limit=1` et la page suivante avec `cursor` | Liste filtrée, plus récentes d'abord, sans doublon. Un `cursor` repris avec un autre filtre : 400 `INVALID_CURSOR`. `state=nope` : 422. | | |
| 15 | Journal d'audit et événements (`PUBLICATION_REQUESTED`, `PUBLICATION_SUBMITTED`, `PUBLICATION_CANCELLED`) | Une entrée par opération, identifiants et compteurs seulement. Aucune trace de `canarie10`. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 22/12/2026 | task/E10.2b-publication-requests-api | non jouée | Écrite avec la tâche ; couverte par `test_publication_requests_api.py` et `test_publication_requests_service.py`. `authorize` et `recheck` sont E10.3. |
