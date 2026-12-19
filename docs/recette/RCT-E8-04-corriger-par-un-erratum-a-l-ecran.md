# RCT-E8-04 — Corriger une page archivée par un erratum depuis l'application

| | |
|---|---|
| Tâche | E8.2 (front) |
| Version minimale | Front de la branche `task/E8.2-front-erratum` ; back-end avec E8.2 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~20 min |
| Règles vérifiées | P7, R3, DOM-03, DOM-09, H-08, INV-1, INV-4, INV-9 |

## Objectif

Préparer un erratum depuis l'écran d'une page archivée et l'ouvrir aussitôt dans l'éditeur. Voir les renvois entre l'erratum et la page corrigée, et les refus clairs quand l'erratum est impossible.

## Scénario en bref

Tu es l'auteur Ben. Une page archivée de ton document contient une erreur. Comme elle ne se modifie plus, tu prépares un erratum : une nouvelle page en construction, ajoutée à la fin du document, qui dit « Corrige la page 1 ». Tu l'archives, puis tu constates que la page 1 renvoie à son erratum. Les dernières étapes vérifient l'invitée Eve, le mode hors connexion et le document scellé.

## Mots utilisés dans cette fiche

- **Erratum** : une page de correction. Elle ne modifie pas la page fautive : elle s'ajoute à la fin du document et renvoie vers elle.
- **Page archivée** : une page figée, avec un numéro définitif et un cadenas.
- **Invitée** : une personne invitée sur un document, qui prépare des pages mais ne les archive pas.

## Se connecter

Comme dans [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) : compte `author@dev.local`, mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement). Puis **« Mes documents »**.

## Prérequis

- `make dev`, `make seed`.
- Un document de Ben avec **une page archivée** (n° 1) et **un brouillon** (voir [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md)).
- Eve invitée sur ce document (voir [RCT-E4-20](RCT-E4-20-inviter-un-contributeur-dans-l-atelier.md)).
- Ada, autre auteur de la même organisation.
- L'adresse `/pages/{id}` de la page n° 1, relevée dans la barre d'adresse de son éditeur avant l'archivage.

## Étapes

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir le brouillon depuis l'atelier. | Aucune section « Corriger cette page ». | | |
| 2 | Ouvrir la page archivée n° 1 par son adresse `/pages/{id}` (notée dans l'éditeur avant de l'archiver : l'application ne liste pas encore les pages archivées). | Section « Corriger cette page » : « Une page archivée ne se modifie pas… » et le bouton « Préparer un erratum ». Aucun renvoi d'erratum. | | |
| 3 | Cliquer sur « Préparer un erratum ». | L'éditeur de la nouvelle page s'ouvre : titre « Erratum — page 1 », « En construction », et le renvoi « Corrige la page 1 ». | | |
| 4 | Cliquer sur le lien « page 1 ». | La page archivée n° 1 s'ouvre. Toujours **aucun** renvoi « Un erratum existe » : l'erratum n'est pas encore archivé. | | |
| 5 | Revenir au document. | Dans l'atelier, l'erratum apparaît après le brouillon, avec le repère « Erratum » sous son titre. | | |
| 6 | Se connecter avec Ada, ouvrir la page n° 1. | Aucun renvoi d'erratum, aucune trace de l'erratum en construction. Pas de bouton « Préparer un erratum ». | | |
| 7 | Avec Ben : compléter l'erratum (un bloc, un auteur), puis l'archiver. | L'erratum prend le numéro 2. | | |
| 8 | Ouvrir la page n° 1 (avec Ben, puis avec Ada). | « Un erratum existe : voir page 2 », avec un lien vers l'erratum. Sur l'erratum, « Corrige la page 1 » reste affiché. | | |
| 9 | Préparer et archiver un second erratum de la page 1. | « 2 errata existent : voir page 2, page 3 », dans l'ordre des numéros. | | |
| 10 | Se connecter avec Eve (invitée), ouvrir la page n° 1, cliquer sur « Préparer un erratum ». | L'éditeur de l'erratum s'ouvre ; Eve peut le remplir, mais aucune section « Archiver la page » n'apparaît. | | |
| 11 | Couper le réseau (mode avion) sur la page n° 1. | Le bouton « Préparer un erratum » est inactif et le message « Vous êtes hors connexion : reconnectez-vous pour préparer un erratum. » s'affiche. Rien n'est envoyé. | | |
| 12 | Avec Ben : supprimer les brouillons, sceller le document, rouvrir la page n° 1. | Plus de bouton « Préparer un erratum ». Les renvois vers les errata archivés restent affichés. | | |
| 13 | Au clavier : Tab jusqu'à « Préparer un erratum », Entrée ; Tab jusqu'au lien « page 1 », Entrée. | Le focus est visible, l'erratum s'ouvre, le lien mène à la page corrigée. | | |

Les refus `ERRATUM_TARGET_INVALID` (« Seule une page archivée peut être corrigée par un erratum. ») et `DOCUMENT_SEALED` (« Le document est scellé : plus aucune page ne peut y être ajoutée, pas même un erratum. ») ne se provoquent pas à l'écran sans course entre deux onglets : ouvrir la page n° 1 dans un second onglet avant l'étape 12, sceller dans le premier, puis cliquer sur « Préparer un erratum » dans le second. Le message du document scellé doit s'afficher.

## Remise en état

`make reset-dev` (jamais en dehors du développement). Un erratum archivé ne se supprime pas : pour rejouer, créer un autre document.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 19/12/2026 | task/E8.2-front-erratum | | non jouée | Écrite avec la tâche ; couverte par `tests/erratum.test.tsx`. |
