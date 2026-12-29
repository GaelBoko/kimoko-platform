# RCT-E13-03 — Superviser la plateforme sans contenu

| | |
|---|---|
| Tâche | E13.5b |
| Version minimale | `main` après fusion d'E13.5b |
| Durée | ~15 min |
| Règles vérifiées | INV-4, INV-5, INV-9, SEC-01, DB-04, DB-25, ADR 0094 |

## Objectif

Vérifier que la supervision centrale et l'exploitant lisent des nombres par organisation, jamais un contenu, avec les bons droits.

## Prérequis

- `make dev`, `make migrate`, `make seed` (organisation canari) et au moins une autre organisation avec une page archivée.
- Alembic privé à `e13_5b_private_platform_superv`.
- `TOKEN_SUP` : `central_supervisor` avec second facteur ; `TOKEN_OP` : `platform_operator` avec second facteur ; `TOKEN_SUP_NOMFA` : le superviseur sans second facteur ; `TOKEN_ADMIN` : un `org_admin`.

## Données

Fictives. Le mot fixe `kimokocanari` des contenus de l'organisation canari sert de canari.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET /api/v1/platform/anomalies` (`TOKEN_SUP`, sans `X-Organization-Id`) | `200`, `since` à 30 jours, une entrée par organisation : `organization_id`, `slug`, `name`, `is_canary`, quatre nombres. L'organisation canari a `is_canary: true`. | | |
| 2 | `GET /api/v1/platform/metrics` avec `TOKEN_SUP` puis `TOKEN_OP` | `200` ; `archived_pages` ≥ 1 pour l'organisation canari, `active_members` égal aux adhésions actives. | | |
| 3 | `GET /api/v1/platform/anomalies` avec `TOKEN_OP` | `403 FORBIDDEN_ACTION`. | | |
| 4 | Les deux routes avec `TOKEN_ADMIN`, puis avec `TOKEN_SUP_NOMFA` | `403 FORBIDDEN_ACTION`, puis `403 MFA_REQUIRED`. | | |
| 5 | Les deux routes avec `TOKEN_SUP` et `X-Organization-Id` | `422 VALIDATION_ERROR`, champ `X-Organization-Id`. | | |
| 6 | `?since=` : il y a 364 jours, il y a 366 jours, demain, une date sans fuseau, `hier` | `200` pour la première, `422` (champ `since`) pour les autres. | | |
| 7 | Chercher `kimokocanari` et les identifiants des documents et pages de l'organisation canari dans les réponses des étapes 1 et 2 et dans `docker logs kimoko-api` | Absents. | | |
| 8 | `$SQL_PRIV "SELECT * FROM app.platform_pilot_metrics()"` en `app_rw` sans portée de plateforme | Refus `PLATFORM_SCOPE_REQUIRED`. | | |

## Remise en état

Aucune : lectures seulement.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
