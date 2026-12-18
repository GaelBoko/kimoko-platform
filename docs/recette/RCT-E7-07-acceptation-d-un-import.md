# RCT-E7-07 — Acceptation d'un import

| | |
|---|---|
| Tâche | E7.3c |
| Version minimale | `main` après fusion d'E7.3c |
| Durée | ~40 min |
| Règles vérifiées | R5, R12, R13, DOM-10, INV-1, INV-2, INV-6, INV-10, API-15, ADR 0051 |

## Objectif

Vérifier, par l'API et `make dev`, que l'acceptation d'un import revu archive ses pages dans l'ordre, une transaction par page, avec les valeurs par défaut de DOM-10 ; que les refus sont clairs ; qu'un échec garde les pages déjà archivées.

## Prérequis

Ceux de RCT-E7-06 : un import de Ben à `awaiting_review` avec au moins 3 pages (par exemple un DOCX de 3 pages), `worker-default` démarré. Jetons : Ben (créateur), Cleo avec second facteur (archiviste), Ada (autre auteur). Chemins sous `/api/v1`, avec `X-Organization-Id`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `POST /imports/{id}/accept` sans `Idempotency-Key` | 428. | | |
| 2 | Ben : `accept` alors que la page 2 n'est pas vérifiée | 422 `IMPORT_PAGES_NOT_REVIEWED`, `pages: [2]` ; l'import reste `awaiting_review`. | | |
| 3 | Ben : `PATCH` page 1 `{"sensitivity":"community_knowledge"}`, vérifier toutes les pages, `accept` | 422 `CONSENT_REQUIRED`, `pages: [1]`. Remettre `none`, vérifier de nouveau. | | |
| 4 | Cleo (archiviste), puis Ada : `accept` | 403, puis 404. | | |
| 5 | Ben : `accept` `{"unsourced_accepted": true}` avec une clé | 202, `state = accepting`, `pages_to_archive = 3`, en-tête `Location`. Rejouer la même clé : même réponse, un seul traitement. | | |
| 6 | Ben : relire `GET /imports/{id}` jusqu'à la fin | `archived_pages` monte jusqu'à 3, puis `state = accepted`. | | |
| 7 | Ben : le document | Trois pages archivées, numéros 1, 2, 3 dans l'ordre du fichier, cadenas et empreinte ; titre « {titre} — page n » (ou celui de la revue), « non datée », auteur = Ben, « Non sourcé » accepté. | | |
| 8 | Ben : ouvrir la page 2 | Un PDF/A dont la pièce jointe est la page du fichier importé. | | |
| 9 | Ben : `accept` une seconde fois | 409 `IMPORT_NOT_REVIEWABLE`. | | |
| 10 | Ben : ajouter une page à la main au document, puis un nouvel import sur ce document | La page s'ajoute à la fin (R13) ; le nouvel import est accepté (le précédent est terminé). | | |
| 11 | Provoquer un échec : arrêter `worker-default` après l'`accept`, retirer Ben de l'organisation (administrateur), relancer le worker | L'import passe en `failed`, `error_code = FORBIDDEN_ACTION`, aucune page. Rétablir Ben ensuite. | | |
| 12 | Journal | `PAGE_CREATED` et `PAGE_ARCHIVED` par page, `IMPORT_ACCEPTED` (`page_count`), ou `IMPORT_ACCEPT_FAILED` ; aucun titre (INV-6). | | |
| 13 | `make audit-verify` | Chaînes intactes. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 18/12/2026 | task/E7.3c-import-accept | non jouée | Écrite avec la tâche ; couverte par `test_import_accept_api.py`. |
