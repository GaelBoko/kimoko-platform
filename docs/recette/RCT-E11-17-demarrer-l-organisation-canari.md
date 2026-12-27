# RCT-E11-17 — Démarrer l'organisation canari

| | |
|---|---|
| Tâche | E11.8 |
| Version minimale | `main` après fusion d'E11.8 |
| Durée | ~30 min |
| Règles vérifiées | SEC-19, INV-3, INV-6, INV-9, ROAD-05, ADR 0082 |

## Objectif

Vérifier que l'organisation canari démarre en `dev` et `staging`, qu'elle est idempotente, refusée en `prod`, et que ses chaînes canari ne sortent nulle part :

- l'organisation, son auteur sans connexion possible, un document privé avec une page archivée scellée et un brouillon ;
- une relance qui ne change rien ;
- le mot `kimokocanari` introuvable sur le portail, l'API publique et OAI-PMH ;
- le test `tests/security/test_canary_leak.py` vert.

## Prérequis

- `make dev`, `make migrate` et `make bootstrap` (l'organisation principale doit exister).
- Raccourcis : `KIMOKO='docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml run --rm --no-deps'` (les commandes `kimoko` tournent dans l'image `api`, comme `make seed`) ; `PUB=https://portail.kimoko.localhost/public/v1` et `OAI=https://portail.kimoko.localhost/oai` (ajouter `-k` à `curl` si besoin) ; `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.

## Données

Aucune à préparer : la commande crée tout. Les chaînes canari ont la forme `kimokocanari <16 caractères hexadécimaux>`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `$KIMOKO api bootstrap-canary --slug canari --name "Organisation canari"` ; `echo $?` (ou `make seed`, ou `make canary`, qui font la même chose) | Code 0. Journal technique avec des identifiants seulement, aucune chaîne `kimokocanari`. | | |
| 2 | `$SQL_PRIV "SELECT slug, is_main, hosting_country FROM app.organization ORDER BY is_main DESC"` | La ligne `canari` existe, `is_main` = faux, même `hosting_country` que l'organisation principale. | | |
| 3 | `$SQL_PRIV "SELECT keycloak_sub, email, display_name FROM app.app_user WHERE keycloak_sub LIKE 'canary:%'"` | `canary:canari`, `canary@canari.invalid`, « Auteur canari ». Aucun compte Keycloak à cette adresse : aucune connexion possible. | | |
| 4 | `$SQL_PRIV "SELECT o.slug, r.role_code FROM app.membership m JOIN app.organization o ON o.id = m.organization_id JOIN app.membership_role r ON r.membership_id = m.id JOIN app.app_user u ON u.id = m.user_id WHERE u.keycloak_sub = 'canary:canari' ORDER BY 1, 2"` | `visitor` dans l'organisation principale, `author` dans `canari`. | | |
| 5 | `$SQL_PRIV "SELECT d.slug, d.state, d.internal_visibility, p.number, p.state, p.sealed_hash IS NOT NULL AS sealed, s.page_id IS NOT NULL AS has_seal FROM app.document d JOIN app.organization o ON o.id = d.organization_id JOIN app.page p ON p.document_id = d.id LEFT JOIN app.page_seal s ON s.page_id = p.id WHERE o.slug = 'canari' ORDER BY p.number NULLS LAST"` | Un document `canari`, `internal_visibility` = `restricted` (H-21), deux pages : la page 1 `archived`, scellée, avec sa ligne `page_seal` ; une page `draft` sans numéro ni sceau. | | |
| 6 | `$SQL_PRIV "SELECT d.title LIKE 'kimokocanari %' FROM app.document d JOIN app.organization o ON o.id = d.organization_id WHERE o.slug = 'canari'"` | Vrai : le titre porte une chaîne canari. | | |
| 7 | Journal : `$SQL_PRIV "SELECT a.seq, a.operation, a.actor_system, a.object_type FROM app.audit_log a JOIN app.organization o ON a.chain_id = 'org:' \|\| o.id WHERE o.slug = 'canari' ORDER BY a.seq"` | `ORGANIZATION_CREATED` (`system:canary`) en premier, puis `ROLE_GRANTED`, la création du document et des pages, `PAGE_ARCHIVED`. `USER_PROVISIONED` est dans la chaîne de l'organisation principale. | | |
| 8 | `$SQL_PRIV "SELECT count(*) FROM app.audit_log WHERE details::text LIKE '%kimokocanari%'"` | `0` : aucune chaîne canari dans le journal. | | |
| 9 | `make audit-verify` | Code 0 : chaînes intactes. | | |
| 10 | Relancer la commande de l'étape 1, puis les étapes 5 et 7 | Code 0. Mêmes pages, aucune nouvelle entrée de journal. | | |
| 11 | `$KIMOKO -e KIMOKO_ENVIRONMENT=prod api bootstrap-canary --slug canari-prod --name "Essai"` ; `echo $?` | Code 1, journal technique `bootstrap_canary_refused`. `SELECT count(*) FROM app.organization WHERE slug = 'canari-prod'` donne `0`. Même refus avec `KIMOKO_ENVIRONMENT=test`. | | |
| 12 | `$SQL_PRIV "SELECT count(*) FROM app.publication_request r JOIN app.organization o ON o.id = r.organization_id WHERE o.slug = 'canari'"` | `0` : l'organisation canari ne publie rien. | | |
| 13 | Portail : chercher `kimokocanari`, puis ouvrir `/canari` | Aucun résultat ; l'organisation n'est pas dans la liste ; sa page est introuvable. | | |
| 14 | `curl -sk "$PUB/search?q=kimokocanari"` ; `curl -sk "$PUB/organizations" \| grep -c canari` | Aucun résultat ; `0`. | | |
| 15 | `for v in ListRecords ListIdentifiers; do curl -sk "$OAI?verb=$v&metadataPrefix=oai_dc" \| grep -c kimokocanari; done` ; `curl -sk "$OAI?verb=ListSets" \| grep -c canari` | `0` à chaque fois. Le test automatique de l'étape 17 couvre les six verbes. | | |
| 16 | `$SQL_PUB "SELECT count(*) FROM pub.organization WHERE slug = 'canari'"` | `0`. | | |
| 17 | Depuis `backend/` : `uv run pytest tests/security/test_canary_leak.py -q` | Tous les tests passent (environ 1 min). | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate bootstrap seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.8-canary-organization | | non jouée | Écrite avec la tâche (démos en pause). Requêtes vérifiées contre `DATABASE_DESIGN.md`. |
