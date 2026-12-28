# RCT-E14-03 — Ouvrir l'application sans réseau

| | |
|---|---|
| Tâche | E14.1 (E14.1b) |
| Version minimale | `task/E14.1-open-offline` |
| Durée | ~30 min |
| Règles vérifiées | SEC-01, H-16, INV-5, INV-9, ARCHITECTURE §16.2 |

## Objectif

Vérifier que Kimoko s'ouvre sans réseau et explique ce qui se passe, sans montrer aucun document,
qu'un service de connexion arrêté ne fait pas quitter l'application, et qu'on ne peut pas se
déconnecter hors ligne.

## Ce que cette version ne couvre pas

- Les **brouillons hors connexion** (E14.2) : aucun document n'est consultable sans réseau.
- Le bouton de reconnexion du bandeau de second facteur est bloqué hors ligne comme « Se
  déconnecter », mais ce bandeau est difficile à provoquer à la main : il n'est pas joué ici.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md), **y compris les étapes 5 à 7** (certificat local), et
  [RCT-E1-02](RCT-E1-02-amorcer-installation.md).
- Stack démarrée depuis cette version : `make dev`, puis `make migrate` et `make seed`.
- **Chrome** ou **Edge**, fenêtre **normale** (pas de navigation privée), et un terminal.
- L'application doit avoir été **ouverte au moins une fois en ligne, puis rechargée**, avant le
  premier essai hors ligne : sans cela, le navigateur affiche sa propre page d'erreur.

## Données

Application `https://app.kimoko.localhost/`, compte `author@dev.local`, mot de passe
`kimoko-dev-password`. « **Hors ligne** » : F12 → **Réseau** → *Offline* ; pour rétablir, choisir
**Pas de limitation** (*No throttling*). Dans la fenêtre installée, F12 s'ouvre de la même façon.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Se connecter, **Mes documents**, **Nouveau document**, titre « Mouyondzi », **Créer le document**. Revenir à **Mes documents**, recharger (F5), se reconnecter si demandé | « Mouyondzi » est dans la liste (adresse `/documents`). F12 → **Application** → **Service workers** : `sw.js` est « activated and is running ». | | |
| 2 | **Hors ligne**, puis recharger (F5) | L'application s'ouvre : « Pas de réseau », « Kimoko a besoin du réseau pour ouvrir votre session et afficher vos documents. Vérifiez votre connexion. », « Vous reviendrez à l'écran demandé après la connexion. » et **Réessayer**. **Aucun document** affiché. | | |
| 3 | Toujours hors ligne, cliquer **Réessayer** | « Toujours pas de réseau. » | | |
| 4 | Rétablir le réseau et attendre quelques secondes | « Le réseau est revenu. » et un bouton **Se connecter**. | | |
| 5 | Cliquer **Se connecter** (le mot de passe peut ne pas être redemandé) | Retour sur **Mes documents** (`/documents`), « Mouyondzi » présent. | | |
| 6 | Au **clavier seul** (Tab, Maj+Tab, Entrée), rejouer les étapes 2 à 5, la souris ne servant qu'à couper et rétablir le réseau | **Réessayer** et **Se connecter** s'atteignent et s'activent, avec un focus visible. | | |
| 7 | F12 → mode appareil, **375 px**. Rejouer les étapes 2 à 4, puis se connecter | Textes lisibles, boutons faciles à toucher, aucun défilement horizontal. | | |
| 8 | Installer Kimoko (icône de la barre d'adresse) et se connecter dans sa fenêtre. La fermer. Couper le réseau du poste (Wi-Fi ou câble), puis rouvrir Kimoko | La fenêtre s'ouvre sur « Pas de réseau », sans document. Si « Se connecter » s'affiche, une autre carte réseau (Docker, WSL, VPN) est restée active : F12 → **Hors ligne**, puis F5. | | |
| 9 | Rétablir le réseau du poste, **Se connecter** | L'application fonctionne. Fermer cette fenêtre et revenir au navigateur. | | |
| 10 | Ouvrir « Mouyondzi » → **Modifier le document**, remplacer le titre par « Saisie hors ligne » **sans** enregistrer. **Hors ligne**, puis cliquer **Se déconnecter** | Déconnexion bloquée : « Vous êtes hors connexion : reconnectez-vous au réseau pour vous déconnecter. » La saisie reste à l'écran. | | |
| 11 | Rétablir le réseau, puis cliquer **Se déconnecter** | Le bouton est de nouveau actif : écran **Se connecter** (la saisie non enregistrée est abandonnée). | | |
| 12 | Dans le terminal : `docker stop kimoko-keycloak-1`. Puis cliquer **Se connecter** et attendre jusqu'à 10 secondes | On **ne quitte pas** Kimoko : « Connexion impossible pour l'instant », « Le service de connexion ne répond pas. Le réseau est peut-être trop faible, ou le service est arrêté. Réessayez dans quelques minutes. » et **Réessayer**. | | |
| 13 | Cliquer **Réessayer** et attendre jusqu'à 10 secondes | « Le service de connexion ne répond toujours pas. » | | |
| 14 | `docker start kimoko-keycloak-1`, attendre qu'il soit `healthy` (`docker ps`), puis cliquer **Réessayer** et se connecter | La connexion aboutit et l'application s'affiche. | | |
| 15 | F12 → **Application** → *Local storage* et *Session storage* de `https://app.kimoko.localhost` | Aucune valeur `access_token`, `refresh_token` ou `id_token`. | | |

## Remise en état

- Rétablir le réseau et vérifier que `kimoko-keycloak-1` tourne (`docker ps`).
- Désinstaller Kimoko (menu **⋮** de sa fenêtre → **Désinstaller**), puis F12 → **Application** →
  **Storage** → **Clear site data**.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E14.1-open-offline | | non jouée | Écrite avec la tâche (démos en pause). |
