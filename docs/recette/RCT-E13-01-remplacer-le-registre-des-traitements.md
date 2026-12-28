# RCT-E13-01 — Remplacer le registre des traitements

| | |
|---|---|
| Tâche | E13.5a |
| Version minimale | `main` après fusion d'E13.5a |
| Durée | ~20 min |
| Règles vérifiées | INV-5, INV-6, SEC-01, SEC-16, API-03, ADR 0096 |

## Objectif

Vérifier que l'administrateur lit et remplace le registre des traitements de son organisation : version (`ETag`) obligatoire, droits, validation, journal sans texte.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Alembic privé à `e13_5a_private_proc_register`.
- Chloé est `org_admin` avec second facteur ; Ben est auteur ; une autre organisation a son propre administrateur.
- `TOKEN_CHLOE`, `TOKEN_BEN` : jetons de développement ; `ORG` : identifiant de l'organisation de Chloé.

## Données

Fictives. Le mot `CANARI-REGISTRE` sert de canari dans les finalités.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET /api/v1/admin/processing-register` (Chloé, `X-Organization-Id: ORG`) | `200`, `items` vide, en-tête `ETag`. | | |
| 2 | `PUT` avec `{"items": []}` sans `If-Match` | `428 PRECONDITION_REQUIRED`. | | |
| 3 | `PUT` avec `If-Match` de l'étape 1 et deux traitements (« Comptes », « Archives », finalité `CANARI-REGISTRE`, une catégorie au moins) | `200`, deux lignes triées par nom, nouvel `ETag`. | | |
| 4 | Rejouer l'étape 3 avec l'ancien `ETag` | `412 VERSION_CONFLICT` avec `server_version`. | | |
| 5 | `PUT` avec le nouvel `ETag` : « Comptes » modifié (durée), « Archives » absent, « Lettre » ajouté | `200`. « Comptes » garde son `id`, « Archives » a disparu, « Lettre » est ajouté. | | |
| 6 | Rejouer l'étape 5 avec l'`ETag` reçu | `200`, même `ETag` : rien n'a changé. | | |
| 7 | `PUT` avec un nom vide, une finalité vide, aucune catégorie, ou deux lignes de même nom | `422 VALIDATION_ERROR` à chaque fois. | | |
| 8 | `GET` avec Ben (auteur) | `403 FORBIDDEN_ACTION`. Chloé sans second facteur : `403 MFA_REQUIRED`. | | |
| 9 | `GET` avec l'administrateur de l'autre organisation | Son registre, vide : rien de celui de Chloé. Chloé avec l'`X-Organization-Id` de l'autre organisation : `404`. | | |
| 10 | `$SQL_PRIV "SELECT operation, details FROM app.audit_log WHERE operation = 'PROCESSING_REGISTER_UPDATED' ORDER BY seq"` | Deux entrées (étapes 3 et 5), détails `{count, added, removed, changed}` seulement. `CANARI-REGISTRE` n'apparaît ni ici ni dans `docker logs kimoko-api`. `make audit-verify` reste vert. | | |

## Remise en état

`$SQL_PRIV "DELETE FROM app.processing_register WHERE organization_id = '<ORG>'"` en développement.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
