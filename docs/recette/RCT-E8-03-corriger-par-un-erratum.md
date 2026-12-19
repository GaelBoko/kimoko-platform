# RCT-E8-03 — Corriger une page archivée par un erratum

| | |
|---|---|
| Tâche | E8.2 |
| Version minimale | `main` après fusion d'E8.2 |
| Durée | ~25 min |
| Règles vérifiées | R3, DOM-03, DOM-09, H-08, H-21, INV-1, INV-2, INV-4, INV-6, INV-9, INV-10 |

## Objectif

Vérifier, par l'API, qu'un erratum se prépare seulement sur une page archivée d'un document non scellé. Il doit s'ajouter en construction à la fin du document et nommer la page qu'il corrige. Le renvoi doit apparaître sur la page corrigée une fois l'erratum archivé, et jamais avant, quel que soit le lecteur.

## Prérequis

- `make dev` et `make seed`.
- Jetons : Ben (auteur), Ada (autre auteur de la même organisation), Eve (invitée sur le document de Ben), et un membre d'une autre organisation.
- Un document de Ben avec une page archivée (n° 1) et un brouillon.
- Les chemins sont sous `/api/v1`, avec l'en-tête `X-Organization-Id`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `GET /pages/{page 1}` | `can.create_erratum = true`, `errata = []`, `corrects_page = null`. Sur le brouillon : `can.create_erratum = false`. | | |
| 2 | Ben : `POST /pages/{page 1}/errata` avec `{}` et une `Idempotency-Key` | 201 : page `draft`, sans numéro, placée après le brouillon. Titre « Erratum — page 1 ». `corrects_page = {id, number: 1}`. | | |
| 3 | Rejouer la même clé | Même réponse, un seul erratum créé. | | |
| 4 | Ben : `POST /pages/{page 1}/errata` avec `{"title":"Correction de la date"}` et `Accept-Language: en` sans titre | Le titre donné est repris ; sans titre, la valeur par défaut est appliquée. | | |
| 5 | Ben : `POST /pages/{brouillon}/errata` | 422 `ERRATUM_TARGET_INVALID` (DOM-03). | | |
| 6 | Ben puis Ada : `GET /pages/{page 1}` | `errata = []` pour les deux tant que l'erratum est en construction. Ada ne voit ni le titre ni l'identifiant de l'erratum (page, liste des pages, document) ; `GET /pages/{erratum}` lui renvoie 404. | | |
| 7 | Ada, un membre d'une autre organisation : `POST /pages/{page 1}/errata` | 403 pour Ada (`can.create_erratum = false`), 404 pour le membre de l'autre organisation. | | |
| 8 | Eve (invitée) : `POST /pages/{page 1}/errata` | 201 ; `can.archive = false` sur l'erratum (H-08). | | |
| 9 | Ben : compléter l'erratum (auteur affiché, un bloc), puis `archive:preview` et `archive` | 200 : l'erratum prend le numéro 2. | | |
| 10 | Ben puis Ada : `GET /pages/{page 1}` | `errata = [{page_id, number: 2}]` pour les deux. Sur l'erratum, `corrects_page.number = 1`. | | |
| 11 | Journal | `PAGE_CREATED` avec `corrects_page_id` à la création ; `PAGE_ERRATUM_ADDED` à l'archivage. Aucun titre dans le journal (INV-6). | | |
| 12 | Ben : supprimer les autres brouillons, sceller le document, puis `POST /pages/{page 1}/errata` | 409 `DOCUMENT_SEALED` (DOM-09) ; `can.create_erratum = false`. | | |
| 13 | `make audit-verify` | Chaînes intactes. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 19/12/2026 | task/E8.2-erratum | non jouée | Écrite avec la tâche ; couverte par `test_erratum_api.py`, `test_page_errata_sql.py` et `test_inv_10_document_sealed.py`. |
