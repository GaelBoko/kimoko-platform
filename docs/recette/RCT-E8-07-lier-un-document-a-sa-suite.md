# RCT-E8-07 — Lier un document à sa suite

| | |
|---|---|
| Tâche | E8.4 |
| Version minimale | `main` après fusion d'E8.4 |
| Durée | ~20 min |
| Règles vérifiées | DOM-02, H-10, DB-23, INV-4, INV-5, INV-9 |

## Objectif

Vérifier, par l'API, qu'un document peut être déclaré suite d'un autre, que la chaîne ne boucle jamais, que le détail se lit dans les deux sens (« suite de », « suivi par ») et qu'un document caché n'apparaît jamais dans la chaîne d'un autre auteur.

## Prérequis

- `make dev` et `make seed`.
- Jetons : Ben et Ada (auteurs de la même organisation), un auteur d'une autre organisation.
- Trois documents de Ben : « Tome 1 », « Tome 2 », « Tome 3 » (en construction). Un document d'Ada, « Fonds caché d'Ada », en construction.
- Un document de Ben scellé, « Scellé » (une page archivée, puis `POST /documents/{id}/seal`).
- Chemins sous `/api/v1`, avec `X-Organization-Id` ; `PATCH` avec `If-Match` (l'`ETag` du `GET`).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `PATCH` Tome 2 `{continues_document_id: Tome 1}` | 200. | | |
| 2 | Ben : `GET` Tome 1, puis Tome 2 | Tome 1 : `continues = null`, `followed_by = [Tome 2]`. Tome 2 : `continues = {id, slug, title, state}` de Tome 1. | | |
| 3 | Ben : `PATCH` Tome 1 `{continues_document_id: Tome 1}` | 422 `VALIDATION_ERROR`, `errors` : `continues_document_id` / `CYCLE`. | | |
| 4 | Ben : `PATCH` Tome 1 `{continues_document_id: Tome 2}` | 422 `CYCLE` (boucle de deux). | | |
| 5 | Ben : Tome 3 continue Tome 2 (200), puis `PATCH` Tome 1 vers Tome 3 | 200 puis 422 `CYCLE` (boucle de trois). | | |
| 6 | Ben : `PATCH` Tome 2 `{continues_document_id: null}`, puis Tome 1 vers Tome 3 | 200 (un lien se retire toujours) ; la chaîne n'est plus une boucle. | | |
| 7 | Ben : deux documents sans lien ; envoyer **en même temps** A→B et B→A | Un 200 et un 422 `CYCLE`, jamais deux 200. | | |
| 8 | Ben : créer « Tome 4 » avec `continues_document_id` = Tome 1 | 201 ; Tome 1 : `followed_by` liste ses deux suites, la plus ancienne d'abord. | | |
| 9 | Ben : créer une suite de « Scellé » | 201 ; `followed_by` de « Scellé » la liste. | | |
| 10 | Ben : `PATCH` « Scellé » `{continues_document_id: Tome 1}` | 409 `DOCUMENT_SEALED`. | | |
| 11 | Ben : continuer « Fonds caché d'Ada » (création ou `PATCH`) | 422 `INVALID`, même réponse que pour un identifiant inconnu. | | |
| 12 | Membre d'une autre organisation : `PATCH` avec un document de Ben comme cible | 422 `INVALID`. `GET` d'un document de Ben : 404. | | |
| 13 | Canari. Modifier directement en base (propriétaire) pour que le document d'Ada continue Tome 1. Ben : `GET` Tome 1 | `followed_by` sans le document d'Ada ; le titre « Fonds caché d'Ada » n'apparaît nulle part dans la réponse. Ada : `GET` de son document : `continues = null`. | | |
| 14 | Chaîne cachée. En base, Tome 1 continue le document d'Ada, qui continue Tome 2. Ben : `PATCH` Tome 2 vers Tome 1 | 422 `CYCLE`, sans le titre du document d'Ada dans la réponse. | | |
| 15 | Journal | Chaque `PATCH` accepté : `DOCUMENT_UPDATED` (champ `continues_document_id`) ; les refus n'écrivent rien. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique
