# RCT-E4-04 — Citer des sources dans une page (R18)

| | |
|---|---|
| Tâche | E4.5a |
| Version minimale | `epic/E4-documents` après fusion d'E4.5a ; migrations jusqu'à `e4_5a_private_source_touch` ; images `migrate` et `api` reconstruites |
| Durée | ~20 min |
| Règles vérifiées | R18, R1, API-03, H-34, SEC-12 |

## Objectif

Citer une source dans un bloc, la réutiliser, la retirer, et vérifier qu'un autre membre ne la voit pas tant que la page est en construction.

## Prérequis

[RCT-E4-03](RCT-E4-03-composer-une-page-avec-des-blocs.md) jouée : `API`, `ORG`, `TOKEN_A`, `TOKEN_B`, une page en construction `PAGE` de A avec un bloc texte `BLOC`. A et B sont auteurs.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET $API/pages/$PAGE` avec `TOKEN_A` | Le bloc a `"unsourced": true` et `"sources": []`. Noter l'`ETag`. | | |
| 2 | `POST $API/blocks/$BLOC/sources` avec `If-Match` et `{"source":{"source_type":"oral_source","reference_text":"Entretien avec Mado, 2025"},"locator":"min. 12:30"}` | `201` ; `type_confirmed` = `false` ; nouvel `ETag`. Noter `SOURCE`. | | |
| 3 | Relire la page | `unsourced` = `false`, la source et son repère sont là. | | |
| 4 | Même appel avec `{"source_id":"$SOURCE"}` | `422`, `errors[0].code` = `ALREADY_LINKED`. | | |
| 5 | Créer une source dont `url` est `javascript:alert(1)` (`POST $API/sources`) | `422`. | | |
| 6 | Avec `TOKEN_B` : `GET $API/sources?q=Mado`, puis `GET $API/sources/$SOURCE` | Liste vide, puis `404`. | | |
| 7 | `DELETE $API/blocks/$BLOC/sources/$SOURCE` avec `TOKEN_A` et l'`ETag` courant | `204` ; le bloc redevient « non sourcé » ; `GET $API/sources/$SOURCE` répond toujours à A. | | |
| 8 | `kimoko audit verify --org <slug>` | Chaîne valide ; `SOURCE_CREATED`, `PAGE_DRAFT_UPDATED` (`source_linked`, `source_unlinked`), sans aucune référence ni URL. | | |

La confirmation du type par l'archiviste et le renvoi vers une page archivée se testeront avec l'archivage (E5).

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.5a-sources` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/documents/test_sources_api.py` |
