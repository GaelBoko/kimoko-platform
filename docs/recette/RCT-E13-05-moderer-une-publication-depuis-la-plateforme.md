# RCT-E13-05 — Modérer une publication depuis la plateforme

| | |
|---|---|
| Tâche | E13.5c |
| Version minimale | `main` après fusion d'E13.5c |
| Durée | ~20 min |
| Règles vérifiées | INV-3, INV-5, INV-6, INV-9, H-12, API-11, SEC-01, DB-04, DB-25, ADR 0095 |

## Objectif

Vérifier que l'exploitant trouve une publication en vigueur par son adresse publique, la suspend puis la reprend, sans jamais recevoir de contenu, et que la trace reste dans le journal de l'organisation.

## Prérequis

- `make dev`, `make migrate`, `make seed` et une publication `published` d'une organisation (par exemple après RCT-E10-xx), avec son adresse de portail `/p/{org}/{slug}`.
- Alembic privé à `e13_5c_private_platform_moder`.
- `TOKEN_OP` : `platform_operator` avec second facteur ; `TOKEN_OP_NOMFA` : le même sans second facteur ; `TOKEN_SUP` : `central_supervisor` avec second facteur ; `TOKEN_ADMIN` : l'`org_admin` de l'organisation.
- Workers lancés (le publisher purge et refait la copie).

## Données

Fictives. Motif : « Signalement transmis à l'exploitant de la plateforme. »

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET /api/v1/platform/publications?org={org}&slug={slug}` (`TOKEN_OP`, sans `X-Organization-Id`) | `200 { id, org, slug, state: "published" }`, rien d'autre. | | |
| 2 | Même appel avec un slug inconnu, puis une organisation inconnue | `404`. | | |
| 3 | `POST /api/v1/platform/publications/{id}/suspend` (`TOKEN_OP`, `Idempotency-Key`, corps `{reason}`) | `202 { id, request_id, state: "suspended", ended_at: null }` ; ni `document_id` ni titre. | | |
| 4 | Ouvrir `/p/{org}/{slug}` sur le portail et chercher un mot de la page | Introuvable (`404`, aucun résultat), sans mention de modération. | | |
| 5 | `$SQL_PRIV` : `SELECT chain_id, actor_role, details FROM app.audit_log WHERE operation = 'PUBLICATION_SUSPENDED' ORDER BY seq DESC LIMIT 1` | Chaîne `org:<id>` de l'organisation, rôle `platform_operator`, `via: "platform"`, `reason_length` ; le motif n'y est pas. `publication_history.details.reason` porte le motif. | | |
| 6 | Rejouer l'étape 3 avec la même clé, puis avec une autre clé | Même réponse ; puis `409 PUBLICATION_INVALID_TRANSITION`. | | |
| 7 | `POST …/resume` (`TOKEN_OP`, nouvelle clé) | `202`, `state: "published"` ; la page revient sur le portail après le passage du publisher ; journal `PUBLICATION_RESUMED` avec `via: "platform"`. | | |
| 8 | `POST …/suspend` avec `TOKEN_SUP`, `TOKEN_ADMIN`, puis `TOKEN_OP_NOMFA` | `403 FORBIDDEN_ACTION` deux fois, puis `403 MFA_REQUIRED`. | | |
| 9 | `POST …/suspend` avec `TOKEN_OP` et `X-Organization-Id`, puis sans `Idempotency-Key` | `422`, puis `428`. | | |
| 10 | `POST /api/v1/publications/{id}/suspend` (route de l'organisation) avec `TOKEN_OP` et `X-Organization-Id` de l'organisation | `404` : l'exploitant n'en est pas membre. | | |
| 11 | Retirer la publication (`TOKEN_ADMIN`, `POST /publications/{id}/withdraw`), puis refaire les étapes 1 et 3 | `404` : elle n'est plus en vigueur. | | |
| 12 | `$SQL_PRIV "SELECT * FROM app.platform_publication_locate('{id}')"` en `app_rw` sans portée de plateforme | Refus `PLATFORM_SCOPE_REQUIRED`. | | |
| 13 | Chercher le titre du document et les textes de la page dans les réponses des étapes 1 à 11 et dans `docker logs kimoko-api` | Absents. | | |

## Remise en état

La publication de l'étape 11 est retirée : en publier une autre pour rejouer la fiche.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
