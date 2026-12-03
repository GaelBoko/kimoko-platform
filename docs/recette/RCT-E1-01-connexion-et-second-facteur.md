# RCT-E1-01 — Se connecter à Kimoko, second facteur des comptes sensibles

| | |
|---|---|
| Tâche | E1.2 (E1.2d : flux de connexion Keycloak) |
| Version minimale | `epic/E1-identity` (d57be94) |
| Durée | ~15 min |
| Règles vérifiées | SEC-01, DEP-14, H-27 (ADR 0015), protection contre la force brute |

## Objectif

Vérifier que la page de connexion de Kimoko fonctionne, qu'un compte ordinaire se connecte avec
son seul mot de passe, et qu'un compte à rôle sensible (administrateur, archiviste, supervision,
exploitation) doit enrôler puis présenter un second facteur.

> On se connecte ici par l'**espace compte** de Keycloak, qui utilise le même flux de connexion
> que l'application ; la connexion à l'application elle-même est l'objet de
> [RCT-E1-04](RCT-E1-04-connexion-application.md). Le refus `403 MFA_REQUIRED` côté API et la
> proposition de reconnexion seront vérifiés dans RCT-E1-05, avec le premier écran
> d'administration (membres, E1.5d).

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée, stack démarrée (`make dev`).
- Le realm Keycloak doit dater d'E1.2d ou après. Keycloak ne réimporte pas un realm existant :
  si la stack a été créée avant le 02/12/2026, lancer `make reset-dev` puis `make dev` (les
  volumes de développement sont détruits et recréés).
- Utiliser une **fenêtre de navigation privée** pour chaque compte (aucune session partagée).
- Une application TOTP sur le téléphone.

## Données

Comptes de développement (mot de passe commun **`kimoko-dev-password`**) :

| Compte | Rôle visé | Second facteur |
|---|---|---|
| `author@dev.local` | auteur | non |
| `admin@dev.local` | administrateur d'organisation | **oui** |

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Fenêtre privée : ouvrir `https://auth.kimoko.localhost/realms/kimoko/account` | Page de connexion de Keycloak **en français**, sans avertissement de certificat | | |
| 2 | Saisir `author@dev.local` et un **mauvais** mot de passe | Message d'erreur « nom d'utilisateur ou mot de passe invalide », aucune indication sur l'existence du compte | | |
| 3 | Saisir `author@dev.local` / `kimoko-dev-password` | L'espace compte s'ouvre **sans** demander de code | | |
| 4 | Dans l'espace compte, ouvrir « Sécurité du compte » › « Connexion » | Aucun authentificateur à usage unique n'est configuré | | |
| 5 | Se déconnecter (menu en haut à droite) et fermer la fenêtre privée | Retour à la page de connexion | | |
| 6 | Nouvelle fenêtre privée : même adresse, `admin@dev.local` / `kimoko-dev-password` | Keycloak affiche l'écran de **configuration de l'authentificateur mobile** avec un QR code (enrôlement obligatoire) | | |
| 7 | Scanner le QR code avec l'application TOTP, saisir le code à 6 chiffres et un nom d'appareil, valider | L'espace compte s'ouvre ; « Connexion » montre un authentificateur configuré | | |
| 8 | Se déconnecter, fermer la fenêtre, rouvrir une fenêtre privée et se reconnecter avec `admin@dev.local` | Après le mot de passe, Keycloak demande le **code à usage unique** (pas de nouvel enrôlement) | | |
| 9 | Saisir un code faux | Refus, nouvel essai proposé | | |
| 10 | Saisir le code affiché par l'application | L'espace compte s'ouvre | | |
| 11 | Fenêtre privée : se reconnecter avec `author@dev.local` | Toujours **aucun** code demandé : seul un compte du groupe `mfa-required` y est soumis | | |

## Remise en état

L'authentificateur enrôlé pour `admin@dev.local` reste en place : les recettes suivantes
demanderont le code. Pour rejouer l'enrôlement (étapes 6 et 7), supprimer l'authentificateur
dans l'espace compte de `admin@dev.local` (« Sécurité du compte » › « Connexion » › Supprimer),
ou repartir de zéro avec `make reset-dev`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| | | | | |
