# RCT-E4-06 — Enregistrer et révoquer un consentement (H-11)

| | |
|---|---|
| Tâche | E4.5c |
| Version minimale | `epic/E4-documents` après fusion d'E4.5c ; migrations jusqu'à `e4_5c_private_draft_consents` ; images `migrate` et `api` reconstruites |
| Durée | ~25 min |
| Règles vérifiées | H-11, DB-13, R1, API-03, ADR 0026 |

## Objectif

Enregistrer un consentement sur un bloc, un consentement communautaire avec sa preuve, vérifier que le nom reste protégé, révoquer, puis supprimer le brouillon.

## Prérequis

[RCT-E4-03](RCT-E4-03-composer-une-page-avec-des-blocs.md) jouée : `API`, `ORG`, `TOKEN_A`, `TOKEN_B`, une page en construction `PAGE` de A avec un bloc `BLOC`. Un PDF sain `PREUVE` téléversé par A avec l'objet « preuve de consentement » ([RCT-E3-01](RCT-E3-01-televerser-un-fichier.md)). Noms fictifs seulement.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `POST $API/consents` avec `{"block_id":"$BLOC","subject_kind":"person","subject_label":"Personne Fictive","consent_type":"image_rights","scope":"archive_and_publish"}` | `201`, `valid` = `true`, **sans** le nom. Noter `ACCORD`. | | |
| 2 | Même appel avec `"subject_kind":"community","consent_type":"community_fpic"` | `422 CONSENT_PROOF_REQUIRED` ; avec `"proof_file_id":"$PREUVE"` : `201`. | | |
| 3 | `GET $API/pages/$PAGE` | Le bloc montre deux consentements (type, portée, validité), sans nom. | | |
| 4 | `GET $API/consents?page_id=$PAGE` avec `TOKEN_A` | `200`, les noms apparaissent. | | |
| 5 | Le même appel avec `TOKEN_B` | `404`. | | |
| 6 | `POST $API/consents/$ACCORD/revoke`, deux fois | `200` (`valid` = `false`), puis `409 CONSENT_ALREADY_REVOKED`. | | |
| 7 | `DELETE $API/pages/$PAGE` avec son `ETag` courant | `204` ; `GET $API/consents?page_id=$PAGE` répond `404`. | | |
| 8 | `kimoko audit verify --org <slug>` | Chaîne valide ; `CONSENT_RECORDED`, `CONSENT_REVOKED`, `CONSENT_DELETED_DRAFT`, sans aucun nom. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.5c-consents` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/documents/test_consents_api.py` |
