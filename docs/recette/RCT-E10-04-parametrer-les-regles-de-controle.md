# RCT-E10-04 — Paramétrer les règles de contrôle

| | |
|---|---|
| Tâche | E10.4b |
| Version minimale | `main` après fusion d'E10.4b |
| Durée | ~25 min |
| Règles vérifiées | API-12, INV-11, DB-16, DB-27, DB-17, ADR 0065 |

## Objectif

Vérifier qu'un administrateur d'organisation paramètre une règle globale par une nouvelle version, sans jamais l'affaiblir : une règle bloquante reste active, une règle de la phase 2 reste inactive, seuls les paramètres que la règle lit sont acceptés. Vérifier que le paramètre agit sur les campagnes de l'organisation seule, et que le journal ne garde aucune valeur.

## Prérequis

- `make dev` et `make seed` ; un worker `default` qui tourne.
- Jetons : Dan (administrateur, avec et sans second facteur), Ben (auteur), un administrateur d'une autre organisation.
- Une demande soumise de Ben dont une page archivée contient un texte qui fait réagir `privacy.pii` à confiance moyenne (par exemple un numéro de téléphone), avec une licence.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Dan sans second facteur : `GET /admin/publication-policies` | 403 `MFA_REQUIRED`. | | |
| 2 | Ben (auteur), puis un autre rôle sans `policy.manage` : `GET` et `PUT` | 403 `FORBIDDEN_ACTION` à chaque fois. | | |
| 3 | Dan avec second facteur : `GET` | 200, 14 règles, toutes `source = global`, `version = 1`. `consent.living_person_sheet` inactive ; `can_disable` vrai pour `privacy.signatures`, `quality.legibility`, `sources.unsourced` seulement. | | |
| 4 | Dan : `PUT …/privacy.pii` avec `{ "parameters": { "high_confidence": 0.95 } }` | 200, `source = organization`, `version = 1`, `global_version = 1`, `parameters.high_confidence = 0.95`, `severity` inchangée (`blocking`). | | |
| 5 | Dan : `PUT …/privacy.pii` avec `{ "parameters": { "high_confidence": 0.9 } }`, puis `GET` | `version = 2`, seuil 0,9 ; la version 1 reste en base (`SELECT` sur `publication_policy`, `organization_id` de l'organisation). La règle globale n'a pas bougé. | | |
| 6 | Dan : `PUT …/integrity.hash` avec `{ "is_active": false }` | 409 `POLICY_NOT_WEAKENABLE`. Aucune ligne ajoutée. | | |
| 7 | Dan : `PUT …/consent.living_person_sheet` avec `{ "is_active": true }` | 409 `POLICY_NOT_WEAKENABLE`. | | |
| 8 | Dan : `PUT …/quality.legibility` avec `{ "is_active": false }` | 200, `is_active` faux, `can_disable` faux ; les campagnes suivantes n'exécutent plus la règle. Réactiver avec `{ "is_active": true }` : 200. | | |
| 9 | Dan : `PUT …/privacy.pii` avec `{ "parameters": { "autre": 1 } }` ; puis `{ "parameters": { "high_confidence": 1.5 } }` ; puis `PUT …/inconnue` | 422 `VALIDATION_ERROR` (champ `parameters.autre`, `UNKNOWN_PARAMETER`) ; 422 (`OUT_OF_RANGE`) ; 404. | | |
| 10 | Ben : autoriser la demande préparée, avec le seuil de l'étape 5, puis lire les résultats | `privacy.pii` donne le résultat attendu pour ce seuil (un seuil plus haut transforme un `failed` en `uncertain`, qui bloque encore jusqu'à la levée, RCT-E10-03). La version appliquée est `policy_version = 2`. | | |
| 11 | L'administrateur de l'autre organisation : `GET` | Les 14 règles `source = global` ; aucun paramètre de la première organisation. | | |
| 12 | Journal d'audit | `POLICY_UPDATED` à chaque `PUT` réussi, avec `code`, `version`, `scope`, `is_active`, noms des paramètres ; aucune valeur (ni `0.95`, ni `0.9`). Rien pour les refus. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 23/12/2026 | task/E10.4b-publication-policies | non jouée | Couverte par les tests unitaires de `policy_settings`, les tests SQL du trigger (`app_rw` et propriétaire), les tests d'intégration de l'API et l'extension d'INV-11. |
