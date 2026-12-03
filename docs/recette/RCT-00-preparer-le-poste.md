# RCT-00 — Préparer le poste de recette

| | |
|---|---|
| Tâche | E0 |
| Version minimale | `main` (43c4f42) |
| Durée | ~30 min la première fois (téléchargements), puis rien |
| Règles vérifiées | — (préparation) |

## Objectif

Installer une fois pour toutes ce qu'il faut pour jouer les autres fiches sur un poste Windows,
macOS ou Linux.

## Prérequis

- Docker Desktop (ou Docker Engine + Compose v2) démarré, avec au moins **8 Go** de mémoire
  attribués (ClamAV seul en prend environ 3).
- Git, GNU Make, `uv` et `pnpm`. Sous Windows : Git Bash, et `make`, `uv`, `pnpm` installés par
  `winget` (`ezwinports.make`, `astral-sh.uv`, `pnpm.pnpm`).
- Un navigateur récent (Firefox, Chrome ou Edge).
- Sur un téléphone : une application d'authentification TOTP (FreeOTP, Aegis, Google
  Authenticator…), pour les comptes sensibles.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir Git Bash (ou un terminal) à la racine du dépôt `kimoko-platform` | Le terminal est dans le dossier qui contient `Makefile` et `CLAUDE.md` | | |
| 2 | Lancer `make help` | La liste des cibles s'affiche (`dev`, `down`, `migrate`, `seed`, `reset-dev`…) | | |
| 3 | Sous Windows uniquement : vérifier si le port 80 est libre. S'il est pris (cas fréquent, `http.sys`), ajouter `KIMOKO_PROXY_HTTP_PORT=8080` dans `infra/compose/.env` (créé par `make dev` à l'étape 4), ou préfixer chaque `make dev` par `KIMOKO_PROXY_HTTP_PORT=8080` | — | | |
| 4 | Lancer `make dev` (le premier démarrage est long : construction de MinIO, signatures ClamAV). À chaque nouvelle version, `make dev` complète `infra/compose/.env` avec les variables nouvelles et affiche leurs noms (« infra/compose/.env: added … ») | La commande se termine sans erreur ; `docker ps` montre les conteneurs `kimoko-*` à l'état `healthy`. Si elle échoue sur `keycloak-dev-users` (« Resource not found … /groups/ »), le realm Keycloak est antérieur à E1.2d : lancer `make reset-dev` puis `make dev` | | |
| 5 | Approuver l'autorité de certificats locale : `docker compose -p kimoko cp proxy:/data/caddy/pki/authorities/local/root.crt ./kimoko-dev-root.crt`, puis sous Windows `certutil -user -addstore Root kimoko-dev-root.crt` (accepter la fenêtre de confirmation). Firefox : Paramètres › Certificats › Importer | La commande indique que le certificat est ajouté | | |
| 6 | Supprimer le fichier `kimoko-dev-root.crt` copié à la racine (il ne doit pas être commité) | `git status` ne le montre plus | | |
| 7 | Fermer puis rouvrir le navigateur, ouvrir `https://app.kimoko.localhost/api/v1/health` | La page affiche `{"status":"ok"}` **sans avertissement de sécurité** | | |

## Remise en état

- Arrêter la stack sans perdre les données : `make down`.
- Repartir de zéro (après un changement du realm Keycloak, ou pour une recette propre) :
  `make reset-dev`, puis `make dev`. L'autorité de certificats change alors : refaire les étapes
  5 à 7.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| | | | | |
