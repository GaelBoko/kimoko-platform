# RCT-E4-05 — Qualifier un bloc et suivre sa validation (R19)

| | |
|---|---|
| Tâche | E4.5b |
| Version minimale | `epic/E4-documents` après fusion d'E4.5b ; image `api` reconstruite |
| Durée | ~15 min |
| Règles vérifiées | R19, H-01, H-35, INV-7 (en partie) |

## Objectif

Changer le statut d'un bloc avec une raison, demander un examen, vérifier les refus, puis le retour à « proposé » quand le texte change ou qu'une source est retirée.

## Prérequis

[RCT-E4-03](RCT-E4-03-composer-une-page-avec-des-blocs.md) jouée : `API`, `ORG`, `TOKEN_A`, `TOKEN_B`, une page en construction `PAGE` de A avec un bloc texte `BLOC`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `POST $API/blocks/$BLOC/trust` avec `{"status":"interpretation","reason":"Témoignage non corroboré"}` | `200` ; statut « interprétation », origine « humain », « proposé ». | | |
| 2 | Même appel sans `reason` | `422`. | | |
| 3 | `{"validation_level":"under_review","reason":"À relire"}` | `200`. | | |
| 4 | `{"validation_level":"validated","reason":"Je confirme"}` avec `TOKEN_A` | `403 VALIDATION_TRANSITION_FORBIDDEN`. | | |
| 5 | `{"status":"documented_fact","reason":"Requalifié"}` | `403` (H-35 : bloc en examen). | | |
| 6 | `PATCH $API/blocks/$BLOC` avec un autre `text_content` et l'`ETag` de la page | `200` ; `validation_level` revenu à `proposed`. | | |
| 7 | `GET $API/blocks/$BLOC/trust-history` | Trois entrées, la plus récente avec la raison `content_changed`. | | |
| 8 | Le même appel avec `TOKEN_B` | `404`. | | |
| 9 | Citer une source sur le bloc (`POST $API/blocks/$BLOC/sources`), puis redemander l'examen comme à l'étape 3 | `201` puis `200` ; « en examen ». | | |
| 10 | Retirer cette source (`DELETE $API/blocks/$BLOC/sources/{id}` avec l'`ETag` de la page), puis relire l'historique | `204` ; bloc revenu à `proposed`, dernière raison `source_removed`. | | |
| 11 | `kimoko audit verify --org <slug>` | Chaîne valide ; `STATUS_CHANGED` sans aucune raison écrite. | | |

La validation par l'archiviste se testera sur une page archivée (E5).

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.5b-trust` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/documents/test_trust_api.py` |
| 08/12/2026 | `task/E4.5d-source-removal` | Claude | non jouée | Étapes 9 et 10 ajoutées (retrait de source) |
