# RCT-E1-04 — Se connecter à l'application et choisir l'organisation active

| | |
|---|---|
| Tâche | E1.6 (première tranche, E1.6a) |
| Version minimale | `epic/E1-identity` après fusion d'E1.6a |
| Durée | ~15 min |
| Règles vérifiées | SEC-01, H-16, H-29 (ADR 0017), ARCHITECTURE §16.2 (PKCE, jeton en mémoire) |

## Objectif

Vérifier qu'on se connecte à l'application Kimoko depuis le navigateur (connexion OpenID
Connect avec PKCE sur Keycloak), que l'écran d'accueil affiche le profil, l'organisation active
proposée par l'API et les rôles qu'on y tient, que le jeton n'est jamais conservé dans le
navigateur, et que la déconnexion ferme la session.

> Le choix entre **plusieurs** organisations et la proposition de reconnexion avec un second
> facteur (`403 MFA_REQUIRED`) sont couverts par les tests automatiques de cette tâche. On les
> joue à la main avec les fiches suivantes : RCT-E1-05 (membres, E1.5d : un administrateur sans
> second facteur reçoit `MFA_REQUIRED`) et RCT-E1-06 (invitation dans une seconde
> organisation, E1.5e).

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée (certificat de la stack installé dans le
  navigateur), stack démarrée avec `make dev` **depuis cette version** : le conteneur `web`
  (l'application) en fait désormais partie.
- [RCT-E1-02](RCT-E1-02-amorcer-installation.md) jouée : installation amorcée.
- [RCT-E1-01](RCT-E1-01-connexion-et-second-facteur.md) étapes 6 et 7 jouées : second facteur
  enrôlé pour `admin@dev.local`.
- Une **fenêtre de navigation privée** par compte.

## Données

| Valeur | |
|---|---|
| Application | `https://app.kimoko.localhost/` |
| Comptes | `author@dev.local` (sans second facteur), `admin@dev.local` (avec second facteur), mot de passe `kimoko-dev-password` |

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `docker ps --filter name=kimoko-web` | Conteneur `kimoko-web` présent, état `healthy` | | |
| 2 | Ouvrir `https://app.kimoko.localhost/` dans une fenêtre privée | Page « Kimoko », texte « Bienvenue sur Kimoko », bouton **Se connecter**. Aucun avertissement de certificat | | |
| 3 | Cliquer **Se connecter** | Redirection vers la page de connexion Kimoko (`auth.kimoko.localhost`). L'adresse contient `client_id=kimoko-web`, `code_challenge=…` et `code_challenge_method=S256` | | |
| 4 | Se connecter avec `author@dev.local` | Retour sur `https://app.kimoko.localhost/` (l'adresse ne garde ni `code=` ni `/auth/callback`). En-tête : « Kimoko », « Organisation active » = `plateforme`, `author@dev.local`, bouton **Se déconnecter**. Titre « Bonjour » suivi du nom affiché (celui de RCT-E1-03 s'il a été modifié) | | |
| 5 | Lire le cadre de l'organisation | Nom `plateforme`, « Organisation principale », « Pays d'hébergement : CG », « Mes rôles dans cette organisation » : **Visiteur** seulement | | |
| 6 | Outils de développement (F12) → **Application** → *Local storage* et *Session storage* de `https://app.kimoko.localhost` | Aucun jeton (`access_token`, `refresh_token`, `id_token`) ; au plus la clé `kimoko.activeOrganization.<id>` (organisation choisie) | | |
| 7 | F12 → **Réseau**, recharger la page | La page revient à « Se connecter » : le jeton n'était qu'en mémoire. Cliquer **Se connecter** : retour direct à l'accueil **sans** ressaisir le mot de passe (session Keycloak encore ouverte) | | |
| 8 | Dans l'onglet **Réseau**, sélectionner la requête `organizations/<id>` | En-têtes de requête : `Authorization: Bearer …` et `X-Organization-Id` égal à l'`id` de l'adresse ; réponse `200` | | |
| 9 | Cliquer **Se déconnecter** | Passage par Keycloak puis retour à l'écran « Se connecter ». Cliquer **Se connecter** : le mot de passe est **redemandé** | | |
| 10 | Nouvelle fenêtre privée : se connecter avec `admin@dev.local` (mot de passe **et** code à usage unique) | Accueil ; rôles dans `plateforme` : **Visiteur** et **Administrateur d'organisation** | | |
| 11 | Sur la page de connexion, cliquer **Annuler** si Keycloak le propose, ou ouvrir `https://app.kimoko.localhost/auth/callback?code=faux&state=faux` | Écran « Se connecter » avec le message « La connexion n'a pas abouti. Vous pouvez réessayer. », sans détail technique | | |

## Remise en état

Fermer les fenêtres privées. Rien n'est écrit en base par cette fiche.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 03/12/2026 | `task/E1.6a-login` | Claude Code | Étapes 1 à 9 et 11 OK | Jouées avec un Chromium piloté (Playwright) : paramètres PKCE, appels `/me` et `/organizations/{id}` avec jeton et `X-Organization-Id`, stockages vides, reconnexion sans mot de passe après rechargement, déconnexion puis mot de passe redemandé, retour de connexion invalide. Étape 10 à jouer par Gael (code à usage unique) |
