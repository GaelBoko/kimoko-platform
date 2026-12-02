# RCT-E1-02 — Amorcer une installation (`kimoko bootstrap`)

| | |
|---|---|
| Tâche | E1.5f (avec E1.5c : passerelle Keycloak) |
| Version minimale | `epic/E1-identity` après fusion d'E1.5f |
| Durée | ~10 min |
| Règles vérifiées | DATABASE_DESIGN §18.2, une seule organisation principale ✅, SEC-01 / H-27 (groupe `mfa-required`) |

## Objectif

Vérifier qu'une installation neuve s'amorce par une seule commande : l'organisation principale
est créée, et le compte désigné devient son premier administrateur (`org_admin`) et le premier
exploitant de la plateforme (`platform_operator`). La commande peut être relancée sans effet de
bord, et elle refuse une seconde organisation principale.

> Le résultat se lit pour l'instant dans les lignes de journal de la commande. Dès E1.5b, la
> fiche RCT-E1-03 le montrera aussi par `GET /me` ; dès E1.6, dans l'écran de l'application.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée.
- Une stack **neuve** pour l'étape 2 : `make reset-dev`, puis `make dev`, puis `make migrate`.
  (Sur une stack déjà amorcée, l'étape 2 donne directement le résultat de l'étape 4.)

## Données

| Valeur | Défaut de `make bootstrap` |
|---|---|
| Slug de l'organisation principale (`ORG`) | `plateforme` |
| E-mail du premier administrateur (`EMAIL`) | `admin@dev.local` (compte de développement existant) |
| Pays d'hébergement (`COUNTRY`) | `CG` |

## Étapes

Dans chaque ligne de résultat, chercher l'événement `bootstrap_done` (ou l'erreur indiquée).
Sous Windows avec le port 80 réservé, préfixer chaque commande par `KIMOKO_PROXY_HTTP_PORT=8080`.

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `make migrate` | Se termine sans erreur | | |
| 2 | `make bootstrap` | Ligne `bootstrap_done` avec `"organization_created": true`, `"account_created": false` (le compte `admin@dev.local` existe déjà dans Keycloak et est seulement relié), `"roles_granted": ["visitor", "org_admin", "platform_operator"]`. Noter `organization_id` et `user_id` | | |
| 3 | Vérifier que la ligne ne contient **aucune adresse e-mail** | Seuls des identifiants et des indicateurs apparaissent (SEC-06) | | |
| 4 | Relancer `make bootstrap` | `bootstrap_done` avec les **mêmes** `organization_id` et `user_id`, `"organization_created": false`, `"roles_granted": []` : rien n'a changé | | |
| 5 | `make bootstrap ORG=autre` | Événement `bootstrap_main_organization_conflict`, la commande se termine en erreur (`Error 1`) : une seule organisation principale | | |
| 6 | `make bootstrap COUNTRY=cg` | Événement `bootstrap_invalid_arguments` avec `["hosting-country"]`, erreur `Error 1` (le pays s'écrit en majuscules ISO) | | |
| 7 | `make bootstrap EMAIL=pas-une-adresse` | `bootstrap_invalid_arguments` avec `["admin-email"]`, erreur `Error 1` | | |
| 8 | Fenêtre privée : `https://auth.kimoko.localhost/realms/kimoko/account`, se connecter avec `admin@dev.local` / `kimoko-dev-password` | Keycloak exige le second facteur (enrôlement TOTP à la première connexion, code ensuite) : le compte est bien dans le groupe `mfa-required` | | |

## Remise en état

Pour rejouer depuis l'étape 2 : `make reset-dev`, `make dev`, `make migrate` (l'autorité de
certificats change : refaire RCT-00 étapes 5 à 7).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 02/12/2026 | `task/E1.5f-bootstrap` | Claude (étapes 1, 2, 3, 4, 5, 6) | OK | Stack neuve après `make reset-dev` ; étapes 7 et 8 non jouées |
