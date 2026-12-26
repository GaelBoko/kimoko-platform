# RCT-E0-01 — Démarrer la stack et vérifier la santé des services

| | |
|---|---|
| Tâche | E0 (E0.2, E0.6, E0.7) |
| Version minimale | `main` (43c4f42) |
| Durée | ~10 min |
| Règles vérifiées | INV-3 (zone publique séparée), séparation des domaines, console Keycloak non exposée |

## Objectif

Vérifier que la stack de développement démarre, que les bases sont migrées, que les deux API
répondent, et que ce qui ne doit pas être exposé ne l'est pas.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée.
- Stack démarrée : `make dev`.

## Données

Aucune.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Dans le terminal : `docker ps --filter name=kimoko` | Au moins `kimoko-proxy-1`, `kimoko-api`, `kimoko-public-api`, `kimoko-portal`, `kimoko-database`, `kimoko-storage`, `kimoko-keycloak-1`, `kimoko-openbao-1`, `kimoko-clamav-1`, `kimoko-freshclam-1`, tous `Up … (healthy)` | | |
| 2 | Lancer `make migrate` | Se termine sans erreur ; relancé une seconde fois, ne fait rien et ne signale aucune erreur | | |
| 3 | Navigateur : `https://app.kimoko.localhost/api/v1/health` | `{"status":"ok"}` | | |
| 4 | Navigateur : `https://app.kimoko.localhost/api/v1/ready` | `{"status":"ok","checks":{"database":"ok"}}` | | |
| 5 | Navigateur : `https://portail.kimoko.localhost/public/v1/health` | `{"status":"ok"}` | | |
| 6 | Navigateur : `https://app.kimoko.localhost/` | Erreur **502** : c'est attendu tant que l'écran de l'application n'existe pas (E1.6) | | |
| 7 | Navigateur : `https://portail.kimoko.localhost/public/v1/health` puis `https://portail.kimoko.localhost/api/v1/health` | La première adresse répond ; la seconde renvoie **404** (page du portail, depuis E11.6a), jamais la réponse de l'API privée : celle-ci n'est pas joignable par le domaine du portail (INV-3) | | |
| 8 | Navigateur : `https://auth.kimoko.localhost/admin/` | **404** : la console d'administration de Keycloak n'est jamais exposée | | |
| 9 | Navigateur : `https://files.kimoko.localhost/` | **403** : le stockage ne répond qu'aux liens présignés | | |
| 10 | Navigateur : `http://app.kimoko.localhost:8080/api/v1/health` (ou port 80 si libre) | Redirection automatique vers `https://` | | |

## Remise en état

Rien à faire. `make down` pour arrêter la stack.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 02/12/2026 | `epic/E1-identity` (7355653) | Claude (étapes 1, 3 à 10) | OK | Joué avec `curl` sur la stack en cours ; étape 2 non jouée |
| 26/12/2026 | task/E11.6a-portal-foundation | | non jouée | Conteneur `kimoko-portal` ajouté (étape 1) ; étape 7 : 404 du portail au lieu de 502. |
