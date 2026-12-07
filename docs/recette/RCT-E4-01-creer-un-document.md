# RCT-E4-01 — Créer et modifier un document (P1)

| | |
|---|---|
| Tâche | E4.2 |
| Version minimale | `epic/E4-documents` après fusion d'E4.2 ; migrations `e4_1a`, `e4_1b` appliquées ; images `migrate` et `api` reconstruites |
| Durée | ~20 min |
| Règles vérifiées | R1, DOM-01, DOM-02, DOM-04, DOM-12, H-21, SEC-02, API-03 |

## Objectif

Créer un document, le modifier avec `If-Match`, montrer qu'un autre membre ne le voit pas tant qu'aucune page n'est archivée.

## Prérequis

[RCT-00](RCT-00-preparer-le-poste.md) jouée ; deux auteurs de l'organisation (`TOKEN_A`, `TOKEN_B`) et un archiviste (`TOKEN_ARCH`, avec second facteur) ; `API`, `ORG` comme dans RCT-E3-01.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -s -i -X POST $API/documents -H "Authorization: Bearer $TOKEN_A" -H "X-Organization-Id: $ORG" -H "Idempotency-Key: $(uuidgen)" -H "Content-Type: application/json" -d '{"title":"Le marché de 1958"}'` | `201`, `slug` = `le-marche-de-1958`, `state` = `in_construction`, en-tête `ETag`. Noter `DOC` et l'ETag. | | |
| 2 | Même appel (autre clé) | `slug` = `le-marche-de-1958-2`. Avec `"slug":"le-marche-de-1958"` : `409 SLUG_TAKEN`. | | |
| 3 | `GET $API/documents?mine=true` (jeton A) | Les deux documents. | | |
| 4 | `GET $API/documents` et `GET $API/documents/$DOC` avec `TOKEN_B`, puis `TOKEN_ARCH` | Liste vide ; `404` (même pour l'archiviste, DOM-12). | | |
| 5 | `PATCH $API/documents/$DOC` avec `{"description":"Notes"}` sans `If-Match` | `428 PRECONDITION_REQUIRED`. | | |
| 6 | Même `PATCH` avec `If-Match: "x"` | `412 VERSION_CONFLICT`, `server_version` = l'ETag courant. | | |
| 7 | Même `PATCH` avec l'ETag de l'étape 1 | `200`, nouvel `ETag`. Rejouer avec l'ancien : `412`. | | |
| 8 | `POST /documents` avec `{"title":"Fonds","is_institutional":true}` (auteur) puis (archiviste) | `403` puis `201`. | | |
| 9 | `kimoko audit verify --org <slug>` | Chaîne valide ; entrées `DOCUMENT_CREATED`/`DOCUMENT_UPDATED` sans titre ni description. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 06/12/2026 | `task/E4.2-documents-api` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/documents/test_documents_api.py` |
