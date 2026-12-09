# RCT-E4-07 — Inviter et retirer un contributeur (H-08)

| | |
|---|---|
| Tâche | E4.6 |
| Version minimale | `epic/E4-documents` après fusion d'E4.6 ; image `api` reconstruite |
| Durée | ~15 min |
| Règles vérifiées | H-08, H-36, DOM-05, INV-5 |

## Objectif

Inviter un membre sur un document en construction, vérifier qu'il y travaille, puis le retirer.

## Prérequis

[RCT-E4-02](RCT-E4-02-ajouter-des-pages.md) jouée : `API`, `ORG`, `TOKEN_A` (auteur), `TOKEN_B` (autre membre, adresse `ADRESSE_B`, identifiant `ID_B`), un document `DOC` de A avec une page `PAGE`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET $API/pages/$PAGE` avec `TOKEN_B` | `404`. | | |
| 2 | `POST $API/documents/$DOC/members` avec `TOKEN_A` et `{"email":"$ADRESSE_B"}` | `201` ; nom affiché, sans adresse. | | |
| 3 | Même appel avec une adresse inconnue | `422`, `errors[0].code` = `UNKNOWN_MEMBER`. | | |
| 4 | `GET $API/pages/$PAGE` avec `TOKEN_B`, puis ajouter un bloc avec l'`ETag` | `200`, puis `201`. | | |
| 5 | `POST $API/documents/$DOC/members` avec `TOKEN_B` | `403`. | | |
| 6 | `DELETE $API/documents/$DOC/members/$ID_B` avec `TOKEN_A` | `204`. | | |
| 7 | `GET $API/pages/$PAGE` avec `TOKEN_B` | `404`, immédiatement. | | |
| 8 | `kimoko audit verify --org <slug>` | Chaîne valide ; `GUEST_INVITED`, `GUEST_REVOKED`. | | |

La visibilité `restricted` d'un document archivé se testera avec l'archivage (E5).

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.6-guests` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/documents/test_guests_api.py` |
