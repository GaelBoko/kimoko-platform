# RCT-E1-03 — Consulter son profil (`/me`), le modifier, lire son organisation

| | |
|---|---|
| Tâche | E1.5b |
| Version minimale | `epic/E1-identity` après fusion d'E1.5b |
| Durée | ~20 min |
| Règles vérifiées | INV-5, API-02, API-04, SEC-01, H-16, H-25, H-29 (ADR 0017) |

## Objectif

Vérifier qu'un membre connecté lit son profil, ses adhésions, ses rôles et son organisation par
défaut, qu'il modifie son nom affiché, son ORCID et sa langue (et rien d'autre), et qu'il lit
l'organisation active : les paramètres ne sont visibles qu'à un administrateur qui a présenté
son second facteur, et une autre organisation répond toujours « introuvable » (404).

> Tant que l'écran de l'application n'existe pas (E1.6, fiche RCT-E1-04), on appelle l'API avec
> `curl` et un jeton obtenu à la main (section « Obtenir un jeton »). Dès E1.6, l'écran affichera
> les mêmes informations.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée (certificat de la stack installé ; après un
  `make reset-dev`, refaire ses étapes 5 à 7), stack démarrée (`make dev`).
- [RCT-E1-02](RCT-E1-02-amorcer-installation.md) jouée : installation amorcée,
  `admin@dev.local` administrateur de l'organisation principale `plateforme`.
- [RCT-E1-01](RCT-E1-01-connexion-et-second-facteur.md) étapes 6 et 7 jouées : second facteur
  enrôlé pour `admin@dev.local`.
- Un terminal Git Bash (les commandes ci-dessous en utilisent la syntaxe). Sous Windows, si
  `curl` signale `CERT_TRUST_REVOCATION_STATUS_UNKNOWN`, ajouter `--ssl-no-revoke`.

## Données

| Valeur | |
|---|---|
| Comptes | `author@dev.local` (sans second facteur), `admin@dev.local` (avec second facteur), mot de passe `kimoko-dev-password` |
| API | `https://app.kimoko.localhost/api/v1` |
| ORCID valide de test | `0000-0002-1825-0097` |
| ORCID invalide (mauvaise clé) | `0000-0002-1825-0098` |

## Obtenir un jeton

Un jeton d'accès dure quelques minutes : en cas de `401` inattendu, en reprendre un.

1. Préparer le défi PKCE :
   ```bash
   cd backend
   eval "$(uv run python -c "import secrets,hashlib,base64; v=secrets.token_urlsafe(48); c=base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b'=').decode(); print(f'V={v}; C={c}')")"
   echo "https://auth.kimoko.localhost/realms/kimoko/protocol/openid-connect/auth?client_id=kimoko-web&response_type=code&scope=openid&redirect_uri=https://app.kimoko.localhost/&code_challenge_method=S256&code_challenge=$C"
   ```
2. Ouvrir l'adresse affichée dans une **fenêtre privée**, se connecter (et saisir le code à usage
   unique pour `admin@dev.local`). Le navigateur arrive sur `https://app.kimoko.localhost/?…`,
   qui affiche une erreur 502 : c'est attendu. Copier la valeur du paramètre `code=` de la barre
   d'adresse (jusqu'au `&` suivant, sans lui).
3. Échanger le code (dans la minute) :
   ```bash
   CODE='<code copié>'
   T=$(curl -s https://auth.kimoko.localhost/realms/kimoko/protocol/openid-connect/token \
     -d grant_type=authorization_code -d client_id=kimoko-web -d "code=$CODE" \
     -d redirect_uri=https://app.kimoko.localhost/ -d "code_verifier=$V" \
     | uv run python -c "import json,sys; print(json.load(sys.stdin)['access_token'])")
   A=https://app.kimoko.localhost/api/v1
   ```

Dans les étapes, `curl … -H "Authorization: Bearer $T"` est abrégé en `curl-T`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -i $A/me` (sans jeton) | `401`, `"code":"UNAUTHENTICATED"` | | |
| 2 | Jeton de `author@dev.local`, puis `curl-T -i $A/me` | `200`, en-tête `Cache-Control: no-store` ; `email` = `author@dev.local`, `orcid` = `null`, `memberships` = une seule adhésion à `plateforme` (`is_main: true`) avec `roles: ["visitor"]`, `default_organization_id` = l'`id` de `plateforme`, `platform_roles: []`. Noter cet `id` dans `M` (`M=<id>`) | | |
| 3 | `curl-T -X PATCH -H "Content-Type: application/json" -d '{"display_name":"  Auteur  de démo ","orcid":"0000-0002-1825-0097","locale":"en"}' $A/me` | `200` ; `display_name` = `Auteur de démo` (espaces superflus retirés), `orcid` renseigné, `locale` = `en` | | |
| 4 | Même commande avec `-d '{"orcid":"0000-0002-1825-0098"}'` | `422 VALIDATION_ERROR`, erreur sur le champ `orcid` | | |
| 5 | Même commande avec `-d '{"email":"autre@example.org"}'` | `422 VALIDATION_ERROR` sur `email` : l'adresse vient de Keycloak et ne se modifie pas ici | | |
| 6 | Même commande avec `-d '{"orcid":null,"locale":"fr"}'` | `200` ; `orcid` = `null`, `locale` = `fr`, `display_name` **inchangé** (`Auteur de démo`) | | |
| 7 | `curl-T -H "X-Organization-Id: $M" $A/organizations/$M` | `200` ; `slug` = `plateforme`, `hosting_country` = `CG`, `settings` = `null`, `can` = `{"manage_members":false,"manage_settings":false}` | | |
| 8 | `curl-T $A/organizations/$M` (sans en-tête d'organisation) | `400 ORGANIZATION_REQUIRED` | | |
| 9 | `curl-T -H "X-Organization-Id: $M" $A/organizations/01a23763-0000-7000-8000-000000000000` | `404 NOT_FOUND` | | |
| 10 | Même adresse avec `-H "X-Organization-Id: 01a23763-0000-7000-8000-000000000000"` | `404 NOT_FOUND`, même corps qu'à l'étape 9 (hors `request_id`) : rien ne distingue une organisation inconnue d'une organisation inaccessible | | |
| 11 | Jeton de `admin@dev.local` (avec le code à usage unique), puis `curl-T $A/me` | `memberships` : `plateforme` avec `["org_admin","visitor"]` ; `platform_roles` = `["platform_operator"]` | | |
| 12 | `curl-T -H "X-Organization-Id: $M" $A/organizations/$M` | `settings` est un **objet** (éventuellement vide `{}`), pas `null` ; `can` = `{"manage_members":true,"manage_settings":true}` | | |

## Remise en état

Rien à défaire : le profil de `author@dev.local` est revenu à `locale` = `fr` et sans ORCID ;
seul son nom affiché reste `Auteur de démo` (le remettre avec `{"display_name":"author Dev"}`
si besoin).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 03/12/2026 | `task/E1.5b-me` | Claude (étapes 1 à 10) | OK | Jeton de `author@dev.local` obtenu par une connexion PKCE scriptée ; étapes 11 et 12 à jouer par Gael (code TOTP de `admin@dev.local`). Dans Git Bash, un accent tapé directement dans `-d` est mal encodé (`400 MALFORMED_REQUEST`) : écrire `é` comme à l'étape 3 |
