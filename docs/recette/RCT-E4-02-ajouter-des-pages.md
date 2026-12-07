# RCT-E4-02 — Ajouter, modifier et réordonner des pages en construction (P2)

| | |
|---|---|
| Tâche | E4.3 |
| Version minimale | `epic/E4-documents` après fusion d'E4.3 ; migrations jusqu'à `e4_3_private_page_touch` ; images `migrate` et `api` reconstruites |
| Durée | ~25 min |
| Règles vérifiées | R1, R7, H-07, DOM-04, DOM-12, API-03, ADR 0023 |

## Objectif

Ajouter des pages à un document, les modifier avec `If-Match`, les réordonner, en supprimer une, et montrer qu'un autre membre ne voit aucun brouillon.

## Prérequis

[RCT-E4-01](RCT-E4-01-creer-un-document.md) jouée : `API`, `ORG`, `TOKEN_A`, `TOKEN_B`, `TOKEN_ARCH`, et un document `DOC` de l'auteur A. On note `H="-H \"Authorization: Bearer $TOKEN_A\" -H \"X-Organization-Id: $ORG\""`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `POST $API/documents/$DOC/pages` avec `{"title":"A","date":{"start":"1958-01-01","precision":"year"}}` | `201`, `state` = `draft`, `number` nul, `draft_position` = 1, en-tête `ETag`. Noter `PAGE_A` et l'ETag. | | |
| 2 | Ajouter de même les pages `B` puis `C` | `draft_position` = 2 puis 3. | | |
| 3 | `PATCH $API/pages/$PAGE_A` avec `{"section_label":"Chapitre 1"}`, sans `If-Match`, puis avec l'ETag de l'étape 1 | `428 PRECONDITION_REQUIRED`, puis `200` et un nouvel `ETag`. | | |
| 4 | Rejouer le `PATCH` avec l'ancien ETag | `412 VERSION_CONFLICT`, `server_version` = l'ETag courant. | | |
| 5 | `PATCH` avec `{"date":{"precision":"year"}}` (sans `start`) | `422 VALIDATION_ERROR`. | | |
| 6 | `POST $API/documents/$DOC/pages:reorder` avec `{"draft_page_ids":["<C>","<B>","<A>"]}` | `200`, ordre C, B, A avec les positions 1, 2, 3. Avec une page oubliée : `422 REORDER_SET_MISMATCH`. | | |
| 7 | `DELETE $API/pages/$PAGE_A` avec son ETag courant (`GET` d'abord : il a changé) | `204` ; `GET` de la page : `404`. | | |
| 8 | `GET $API/documents/$DOC/pages` et `GET $API/pages/<B>` avec `TOKEN_B`, puis `TOKEN_ARCH` | `404` à chaque fois (R1, DOM-12). | | |
| 9 | `GET $API/documents/$DOC` (jeton A) | `pages` = 0 archivée, 2 brouillons. | | |
| 10 | `kimoko audit verify --org <slug>` | Chaîne valide ; `PAGE_CREATED`, `PAGE_DRAFT_UPDATED`, `PAGE_REORDERED`, `PAGE_DELETED_DRAFT`, sans aucun titre. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.3-draft-pages` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/documents/test_pages_api.py` (dont le cas du fonds institutionnel, ADR 0023) |
