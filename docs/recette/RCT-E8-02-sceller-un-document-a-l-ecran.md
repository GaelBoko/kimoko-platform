# RCT-E8-02 — Sceller un document depuis l'application

| | |
|---|---|
| Tâche | E8.1 (front) |
| Version minimale | Front de la branche `task/E8.1-front-seal` ; back-end avec E8.1 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~20 min |
| Règles vérifiées | P6, R9, DOM-06, DOM-09, INV-10, SEC-02 |

## Objectif

Sceller un document depuis son écran : lire l'avertissement, saisir la confirmation, constater que plus aucune page ne peut y être ajoutée, et voir les refus clairs quand le scellement est impossible.

## Scénario en bref

Tu es l'auteur Ben. Un document a deux pages archivées et un brouillon. Tu essaies de le sceller : Kimoko te montre d'abord que le brouillon bloque, avec un lien vers lui. Tu l'archives, tu retentes, et cette fois tu saisis « SCELLER » suivi de l'identifiant du document : le document devient scellé. Les dernières étapes vérifient qu'on ne peut plus rien y ajouter et que seuls les bons comptes voient le bouton.

## Mots utilisés dans cette fiche

- **Sceller un document** : le figer pour toujours. Plus aucune page ne peut y être ajoutée, pas même un erratum (une page de correction). Les pages déjà archivées ne changent pas.
- **Identifiant du document** : le court nom de l'adresse du document (par exemple « mouyondzi »). Il est affiché dans la consigne de la fenêtre de confirmation.
- **Brouillon** : une page encore en construction.

## Se connecter

Comme dans [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) : compte `author@dev.local`, mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement). Puis **« Mes documents »**.

## Prérequis

- `make dev`, `make seed`.
- Un document de Ben avec **deux pages archivées** et **un brouillon** (voir [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) pour archiver une page).
- Un second document de Ben **sans page archivée** (en construction).
- Un compte archiviste (Cleo) et un autre auteur (Ada), pour l'étape 13.

## Étapes

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir le document sans page archivée. | Pas de bouton « Sceller le document… ». | | |
| 2 | Ouvrir le document avec deux pages archivées et un brouillon. | Un bouton « Sceller le document… ». | | |
| 3 | Cliquer dessus. | Une fenêtre « Sceller le document » : avertissement « Sceller est définitif : plus aucune page ne pourra être ajoutée… pas même un erratum… », consigne « Pour confirmer, saisissez « SCELLER mouyondzi » », bouton « Sceller définitivement » inactif. | | |
| 4 | Saisir « SCELLER », puis « sceller mouyondzi », puis « SCELLER autre ». | Le bouton reste inactif à chaque fois ; rien n'est envoyé. | | |
| 5 | Saisir exactement « SCELLER mouyondzi » (avec l'identifiant de ton document), cliquer sur « Sceller définitivement ». | Un message « Archivez ou supprimez les pages en construction avant de sceller. » et la liste « Pages en construction » avec un lien. La fenêtre reste ouverte. | | |
| 6 | Cliquer sur le lien du brouillon. | L'éditeur de ce brouillon s'ouvre. L'archiver (ou le supprimer), puis revenir au document. | | |
| 7 | Ouvrir un document avec un import en cours (voir [RCT-E7-08](RCT-E7-08-importer-un-fichier-a-l-ecran.md)), tenter de le sceller. | « Un import est en cours pour ce document : terminez-le ou rejetez-le avant de sceller. » | | |
| 8 | Revenir au document sans brouillon, ouvrir la fenêtre, appuyer sur Échap. | La fenêtre se ferme, la saisie est effacée, le focus revient au bouton « Sceller le document… ». | | |
| 9 | Rouvrir la fenêtre, saisir la bonne phrase, cliquer sur « Sceller définitivement ». | La fenêtre se ferme. Le document est « Scellé » (cadenas) ; le texte « Document scellé : plus aucune page ne peut y être ajoutée. » remplace l'atelier. Le bouton « Sceller le document… » a disparu. | | |
| 10 | Chercher « Importer un fichier dans ce document » et l'ajout d'une page. | Aucun des deux n'est proposé. | | |
| 11 | Recharger la page. | Le document reste scellé. | | |
| 12 | Couper le réseau (mode avion) sur un document scellable, regarder le bouton. | Le bouton est inactif et le message « Vous êtes hors connexion : sceller est irréversible… » s'affiche. Aucune fenêtre ne s'ouvre. | | |
| 13 | Se connecter avec Cleo (archiviste, second facteur), ouvrir le document de Ben ; puis avec Ada (autre auteur), faire de même. | Ni Cleo ni Ada n'ont le bouton « Sceller le document… » : le droit de sceller revient à l'auteur du document (et à l'administrateur d'un fonds institutionnel), pas à l'archiviste ni à un autre auteur. Ada voit le document seulement s'il est lisible pour elle (page archivée, visibilité interne « organisation ») ; sinon il est introuvable. | | |
| 14 | Au clavier : Tab jusqu'au bouton, Entrée, saisie, Entrée. | La fenêtre garde le focus, la saisie se valide par Entrée, le focus est visible. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement). Un document scellé ne se « descelle » pas : pour rejouer, créer un autre document.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 19/12/2026 | task/E8.1-front-seal | | non jouée | Écrite avec la tâche ; couverte par `tests/sealDocument.test.tsx`. |
