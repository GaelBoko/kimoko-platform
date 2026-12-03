# RCT-E1-05 — Gérer les membres : rôles, retrait, dernier administrateur protégé

| | |
|---|---|
| Tâche | E1.5d (E1.5d1 liste, E1.5d2 rôles et retrait), E1.6b (écran « Membres ») |
| Version minimale | `epic/E1-identity` après fusion d'E1.5d2 (partie A), d'E1.6b (partie B) |
| Durée | ~25 min |
| Règles vérifiées | INV-5, API-02, API-05, SEC-01, DEP-14, H-30 (ADR 0018) |

## Objectif

Vérifier qu'un administrateur d'organisation, avec son second facteur, liste les membres,
change leurs rôles et révoque une adhésion ; que l'organisation garde toujours un
administrateur (`409 LAST_ORG_ADMIN`) ; qu'un membre qui reçoit un rôle sensible doit ensuite
présenter un second facteur (`403 MFA_REQUIRED` avec son ancien jeton, enrôlement à la
connexion suivante).

> Partie A : l'API, avec `curl` et des jetons copiés depuis l'application (contrôles fins).
> Partie B : le même parcours dans l'écran « Membres » de l'application (E1.6b).

## Prérequis

- [RCT-E1-04](RCT-E1-04-connexion-application.md) jouée (application accessible, second facteur
  de `admin@dev.local` enrôlé).
- Stack démarrée avec `make dev` **depuis cette version**.
- Un terminal Git Bash. Sous Windows, si `curl` signale `CERT_TRUST_REVOCATION_STATUS_UNKNOWN`,
  ajouter `--ssl-no-revoke`.

## Données

| Valeur | |
|---|---|
| Comptes | `admin@dev.local` (administrateur, avec second facteur), `author@dev.local`, `visitor@dev.local` ; mot de passe `kimoko-dev-password` |
| API | `https://app.kimoko.localhost/api/v1` |

## Obtenir les jetons

Pour chaque compte, dans **sa propre fenêtre privée** : se connecter à
`https://app.kimoko.localhost/`, ouvrir F12 → **Réseau**, recharger puis se reconnecter,
sélectionner la requête `me`, et copier la valeur de l'en-tête de requête `Authorization` sans
le mot `Bearer`. Un jeton dure 5 minutes : en reprendre un en cas de `401`.

```bash
A=https://app.kimoko.localhost/api/v1
TA='<jeton de admin@dev.local>'; TU='<jeton de author@dev.local>'; TV='<jeton de visitor@dev.local>'
M=$(curl -s -H "Authorization: Bearer $TA" $A/me | grep -o '"default_organization_id":"[^"]*"' | cut -d'"' -f4)
U=$(curl -s -H "Authorization: Bearer $TU" $A/me | grep -o '"id":"[^"]*"' | head -1 | cut -d'"' -f4)
V=$(curl -s -H "Authorization: Bearer $TV" $A/me | grep -o '"id":"[^"]*"' | head -1 | cut -d'"' -f4)
D=$(curl -s -H "Authorization: Bearer $TA" $A/me | grep -o '"id":"[^"]*"' | head -1 | cut -d'"' -f4)
echo "org=$M author=$U visitor=$V admin=$D"
```

`M` doit être l'identifiant de `plateforme`. Dans les étapes, `curl -s -H "Authorization: Bearer $TA" -H "X-Organization-Id: $M"` est abrégé en `curl-A` (même chose avec `$TU` : `curl-U`, `$TV` : `curl-V`).

## Partie A — par l'API

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl-U -i $A/organizations/$M/members` | `403`, `"code":"FORBIDDEN_ACTION"` : un auteur ne gère pas les membres | | |
| 2 | `curl-A $A/organizations/$M/members` | `200` ; `items` contient `admin@dev.local` (`["org_admin","visitor"]`), `author@dev.local` et `visitor@dev.local` (`["visitor"]`) ; `next_cursor` = `null` | | |
| 3 | `curl-A "$A/organizations/$M/members?limit=1"` puis la même adresse avec `&cursor=<next_cursor>` | Un membre par page ; la deuxième page commence au membre suivant | | |
| 4 | `curl-A -X PUT -H "Content-Type: application/json" -d '{"roles":["visitor","author"]}' $A/organizations/$M/members/$U/roles` | `200` ; `roles` = `["author","visitor"]` | | |
| 5 | Même commande avec `-d '{"roles":["validator"]}'` | `422 VALIDATION_ERROR` sur `roles` (rôle de phase 2) | | |
| 6 | `curl-A -X PUT -H "Content-Type: application/json" -d '{"roles":["visitor"]}' $A/organizations/$M/members/$D/roles` | `409`, `"code":"LAST_ORG_ADMIN"` : l'administrateur ne peut pas se retirer son propre rôle | | |
| 7 | `curl-A -i -X DELETE $A/organizations/$M/members/$D` | `409 LAST_ORG_ADMIN` | | |
| 8 | `curl-A -X PUT -H "Content-Type: application/json" -d '{"roles":["visitor","org_admin"]}' $A/organizations/$M/members/$V/roles` | `200` ; `visitor@dev.local` est maintenant administrateur | | |
| 9 | Avec l'**ancien** jeton du visiteur (obtenu avant l'étape 8, sans second facteur) : `curl-V -i $A/organizations/$M/members` | `403`, `"code":"MFA_REQUIRED"` | | |
| 10 | Dans la fenêtre privée du visiteur : **Se déconnecter**, puis **Se connecter** | Après le mot de passe, Keycloak demande d'enrôler un second facteur (code à usage unique) : le compte est entré dans le groupe `mfa-required` | | |
| 11 | `curl-A -X PUT -H "Content-Type: application/json" -d '{"roles":["visitor"]}' $A/organizations/$M/members/$V/roles` | `200` ; il reste un administrateur (`admin@dev.local`) | | |
| 12 | `curl-A -i -X DELETE $A/organizations/$M/members/$V`, puis l'étape 2 | `204` ; `visitor@dev.local` n'apparaît plus dans la liste | | |
| 13 | Rejouer la commande de l'étape 12 | `404 NOT_FOUND` : l'adhésion est déjà révoquée | | |
| 14 | `curl-A -i -X DELETE $A/organizations/01a23763-0000-7000-8000-000000000000/members/$U` | `404 NOT_FOUND` : une autre organisation n'existe pas pour l'administrateur | | |

## Partie B — dans l'écran « Membres »

Rejouer d'abord la remise en état de la partie A si elle a été jouée. Chaque compte dans sa
propre fenêtre privée.

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| B1 | Se connecter avec `author@dev.local` | Pas de bouton **Gérer les membres** sous « Mes rôles dans cette organisation » | | |
| B2 | Se connecter avec `admin@dev.local` (mot de passe et code) | Bouton **Gérer les membres** visible ; le cliquer : « Membres de plateforme », une carte par membre (nom, adresse, « Membre depuis le … », cases des rôles cochées selon ses rôles) | | |
| B3 | Sur la carte de `author@dev.local`, cocher **Auteur** | **Enregistrer les rôles** devient actif ; le cliquer : « Rôles enregistrés. » | | |
| B4 | Sur sa propre carte (`admin@dev.local`), décocher **Administrateur d'organisation** puis **Enregistrer les rôles** | Message « L'organisation doit garder au moins un administrateur : nommez-en un autre avant. » ; la case reste à recocher, rien n'a changé en base | | |
| B5 | Sur sa propre carte, **Retirer de l'organisation** puis confirmer | Même message : le dernier administrateur ne peut pas partir | | |
| B6 | Se connecter avec `visitor@dev.local` dans une autre fenêtre privée (garder la fenêtre ouverte). Puis, côté administrateur, cocher **Administrateur d'organisation** sur sa carte et **Enregistrer les rôles** | « Rôles enregistrés. » | | |
| B7 | Côté visiteur : recharger, **Se connecter** (sans ressaisie), puis **Gérer les membres** | Bandeau « Cette action demande un second facteur d'authentification… » avec le bouton **Se reconnecter avec un second facteur** | | |
| B8 | Cliquer **Se reconnecter avec un second facteur** | Keycloak demande d'enrôler un code à usage unique (le compte est entré dans le groupe `mfa-required`) ; après enrôlement, retour à l'accueil de l'application ; **Gérer les membres** affiche maintenant la liste | | |
| B9 | Côté administrateur : sur la carte de `visitor@dev.local`, décocher **Administrateur d'organisation**, enregistrer, puis **Retirer de l'organisation** et confirmer | La carte disparaît de la liste | | |
| B10 | Sur la carte de `author@dev.local`, **Retirer de l'organisation** puis **Annuler** dans la fenêtre de confirmation | Rien ne se passe : l'auteur reste membre | | |

## Remise en état

- Remettre l'auteur visiteur seulement : étape 4 avec `-d '{"roles":["visitor"]}'`.
- `visitor@dev.local` reste révoqué et, conformément à H-30 (ADR 0018), dans le groupe
  `mfa-required`. Aucune autre fiche ne l'utilise. Pour tout remettre à zéro : `make reset-dev`
  (détruit les données de développement), puis `make dev` et `make bootstrap`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 03/12/2026 | `task/E1.6b-members-screen` | Claude Code | Partie B : B1 OK ; écran affiché avec une liste simulée (navigateur piloté), refus de la vraie API pour l'auteur affiché « Vous n'avez pas le droit de gérer les membres de cette organisation. » | B2 à B10 demandent le code de `admin@dev.local` : à jouer par Gael ; couverts par les tests Vitest de l'écran |
| 03/12/2026 | `task/E1.5d2-member-roles` | Claude Code | Étape 1 OK, plus le refus du `PUT` et du `DELETE` pour l'auteur (`403`) et le `404` d'une autre organisation | Les étapes avec `admin@dev.local` demandent son code à usage unique : à jouer par Gael. Les mêmes cas sont couverts par `tests/integration/identity/test_members_api.py` (22 tests, dont deux administrateurs qui se retirent en même temps) |
