# RCT-E4-03 — Composer une page avec des blocs (P2)

| | |
|---|---|
| Tâche | E4.4 |
| Version minimale | `epic/E4-documents` après fusion d'E4.4 ; migrations jusqu'à `e4_3_private_page_touch` ; images `migrate` et `api` reconstruites |
| Durée | ~30 min |
| Règles vérifiées | R1, API-03, SEC-11, SEC-10, INV-11, DOMAIN_MODEL §5.5 |

## Objectif

Ajouter à une page des blocs de texte et de fichier, les modifier, les réordonner et les supprimer ; vérifier les refus (contenu hors schéma, trop gros, fichier d'autrui ou du mauvais type).

## Prérequis

[RCT-E4-02](RCT-E4-02-ajouter-des-pages.md) jouée : `API`, `ORG`, `TOKEN_A`, `TOKEN_B`, un document `DOC`. Une image saine `FICHIER` téléversée par A avec l'objet « fichier de bloc » ([RCT-E3-01](RCT-E3-01-televerser-un-fichier.md), [RCT-E3-02](RCT-E3-02-verifier-un-televersement.md)).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `POST $API/documents/$DOC/pages` avec `{"title":"Blocs","blocks":[{"type":"text","text_content":{"type":"doc","content":[{"type":"paragraph","content":[{"type":"text","text":"Le marché"}]}]}}]}` | `201` ; un bloc en position 1, `text_plain` = « Le marché », `unsourced` = `true`, `trust` = fait documenté, humain, proposé. Noter `PAGE` et l'`ETag`. | | |
| 2 | `POST $API/pages/$PAGE/blocks` avec `{"type":"image","file_id":"$FICHIER","caption":"Samedi"}`, sans `If-Match`, puis avec l'`ETag` | `428`, puis `201` ; `file` donne le type et la taille d'origine ; nouvel `ETag`. | | |
| 3 | Même appel avec `"type":"pdf"` | `422`, `errors[0].code` = `MEDIA_TYPE_MISMATCH`. | | |
| 4 | Avec `TOKEN_B` sur un document de B, attacher `$FICHIER` | `422`, `errors[0].code` = `UNKNOWN_FILE` (le fichier d'autrui n'est pas confirmé). | | |
| 5 | Bloc texte dont une marque `link` a `"href":"javascript:alert(1)"`, puis un bloc dont un nœud est `iframe` | `422` à chaque fois. | | |
| 6 | Bloc texte de plus de 1 Mio | `413 PAYLOAD_TOO_LARGE`. | | |
| 7 | `PATCH $API/blocks/<texte>` avec `{"sensitivity":"sacred","sacred_archive_requested":true}` | `200`, nouvel `ETag`. | | |
| 8 | `POST $API/pages/$PAGE/blocks:reorder` avec `{"block_ids":["<image>","<texte>"]}` | `200`, ordre inversé ; avec un seul identifiant : `422 REORDER_SET_MISMATCH`. | | |
| 9 | `GET $API/pages/$PAGE/files/$FICHIER:download-url`, puis suivre `url` | `200`, l'image s'affiche ; après 60 s, le même lien répond `404`. | | |
| 10 | `GET $API/pages/$PAGE` et le lien de l'étape 9 (demande) avec `TOKEN_B` | `404`. | | |
| 11 | `DELETE $API/blocks/<texte>` avec l'`ETag` courant | `204` ; la page n'a plus qu'un bloc, en position 1. | | |
| 12 | `kimoko audit verify --org <slug>` | Chaîne valide ; `PAGE_DRAFT_UPDATED` (`block_added`, `block_updated`, `blocks_reordered`, `block_removed`) et `FILE_ACCESSED`, sans aucun texte ni légende. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.4b-blocks-api` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/documents/test_blocks_api.py` (le suivi du lien, étape 9, par `tests/integration/ingestion/test_download_file.py`) |
