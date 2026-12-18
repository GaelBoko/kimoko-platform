# RCT-E8-01 — Sceller un document

| | |
|---|---|
| Tâche | E8.1 |
| Version minimale | `main` après fusion d'E8.1 |
| Durée | ~25 min |
| Règles vérifiées | R8, R9, DOM-06, DOM-09, INV-6, INV-9, INV-10, DB-23, ADR 0052 |

## Objectif

Vérifier, par l'API, qu'un document ne se scelle qu'avec une confirmation typée, sans brouillon et avec au moins une page archivée ; qu'une fois scellé plus aucune page ne s'y ajoute ; que seul l'auteur scelle.

## Prérequis

`make dev`, `make seed`. Jetons : Ben (auteur), Cleo avec second facteur (archiviste), Ada (autre auteur), un membre d'une autre organisation. Un document de Ben avec une page archivée. Chemins sous `/api/v1`, avec `X-Organization-Id`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `GET /documents/{id}` | `can.seal = true` (document `archived`). Pour un document sans page archivée : `false`. | | |
| 2 | Ben : `POST /documents/{id}/seal` sans `Idempotency-Key` | 428. | | |
| 3 | Ben : `seal` avec `{"confirmation":"SCELLER"}`, puis `sceller {slug}`, puis `SCELLER autre` | 422 `SEAL_CONFIRMATION_INVALID` à chaque fois ; le document reste `archived`. | | |
| 4 | Ben : ajouter un brouillon, puis `seal` correctement confirmé | 409 `DRAFT_PAGES_REMAIN` avec `draft_page_ids` = le brouillon. Supprimer ou archiver le brouillon. | | |
| 5 | Ben : `seal` d'un document sans page archivée | 409 `NO_ARCHIVED_PAGE`. | | |
| 6 | Ben : un import en cours sur le document, puis `seal` | 409 `IMPORT_IN_PROGRESS`. Terminer ou rejeter l'import. | | |
| 7 | Cleo (archiviste), Ada, un membre d'une autre organisation : `seal` | 403, 404, 404. | | |
| 8 | Ben : `seal` avec la bonne confirmation `SCELLER {slug}` et une clé | 200 : `state = sealed`, `sealed_at`, `sealed_by`, `page_count`. Rejouer la même clé : même réponse, un seul scellement. | | |
| 9 | Ben : `seal` une seconde fois avec une autre clé | 409 `DOCUMENT_SEALED`. | | |
| 10 | Ben : ajouter une page (`POST /documents/{id}/pages`) | 409 `DOCUMENT_SEALED` (INV-10) ; `can.seal = false`, `can.archive_pages = false`. | | |
| 11 | Ben : `PATCH` du titre, puis de `internal_visibility` | 409 `DOCUMENT_SEALED`, puis 200 (DB-23). | | |
| 12 | Journal | `DOCUMENT_SEALED` avec `page_count`, sans titre (INV-6). | | |
| 13 | `make audit-verify` | Chaînes intactes. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 18/12/2026 | task/E8.1-document-seal | non jouée | Écrite avec la tâche ; couverte par `test_document_seal_api.py` et `test_inv_10_document_sealed.py`. |
