# RCT-E8-05 — Lire un document dans le temps depuis l'application

| | |
|---|---|
| Tâche | E8.3 (front) |
| Version minimale | Front de la branche `task/E8.3-front-timeline` ; back-end avec E8.3 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~20 min |
| Règles vérifiées | R1, H-21, INV-4, INV-5, INV-9 |

## Objectif

Lire les pages archivées d'un document de la plus ancienne à la plus récente, restreindre la lecture à une période, et constater que les pages non datées viennent à part, après les autres.

## Scénario en bref

Tu es l'auteur Ben. Son document a six pages archivées (dont deux non datées) et un brouillon. Depuis le document, tu ouvres « Lire dans le temps » : les pages datées s'affichent de la plus ancienne à la plus récente, puis les pages non datées sous leur propre titre. Tu restreins à une période, tu essaies une période à l'envers, tu charges la suite, puis tu coupes le réseau.

## Mots utilisés dans cette fiche

- **Page datée** : page dont la date est connue, au jour, au mois, à l'année ou à la décennie.
- **Période** : un intervalle « Du… Au… ». Une page y figure si sa propre période le chevauche, même en partie.
- **Erratum** : page qui corrige une page archivée. Le mot « Erratum » est écrit sur sa ligne.

## Se connecter

Compte `author@dev.local`, mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement). Puis **« Mes documents »**.

## Prérequis

- `make dev`, `make seed`.
- Le document de [RCT-E8-04](RCT-E8-04-lire-un-document-dans-le-temps.md) : six pages archivées (2 mai 1960, année 1959, non datée, 1er janvier 1959, non datée, mars 1958) et un brouillon « Brouillon témoin ».
- Un document de Ben sans page archivée.
- Pour l'étape 9, un document de plus de 50 pages archivées (sinon sauter l'étape).

## Étapes

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir le document sans page archivée, puis le lien « Lire dans le temps ». | Un lien à bordure (pas le bouton plein). Le titre « Lire dans le temps » et « Aucune page archivée dans ce document pour l'instant. » Pas de bouton « Effacer la période ». | | |
| 2 | Revenir (« ← Retour au document »), ouvrir le document de six pages, puis « Lire dans le temps ». | Quatre pages datées dans l'ordre mars 1958, année 1959, 1er janvier 1959, 2 mai 1960 ; titre « Pages datées » ; puis « Pages non datées » avec « Classées par numéro. » et deux lignes marquées « Non datée ». Le brouillon est absent. | | |
| 3 | Lire une ligne. | Le numéro en marge (trait plein), le titre en lien, la date, la section et l'auteur s'ils existent. Une page d'erratum porte « Erratum ». Chaque ligne porte le cadenas « Scellé » tant que le document n'est pas scellé. | | |
| 4 | Saisir Du 1959-06-01, laisser Au vide, « Appliquer la période ». | Seules l'année 1959 et le 2 mai 1960 : les pages non datées disparaissent, et aucun titre « Pages non datées ». | | |
| 5 | Saisir Du 1960-02-01 et Au 1960-01-01, « Appliquer la période ». | Un message « La date de début doit précéder la date de fin. » sous « Du », le champ est signalé et reçoit le focus. La liste précédente reste affichée. | | |
| 6 | Saisir une période sans page (Du 1900-01-01, Au 1900-12-31). | « Aucune page archivée ne correspond à cette période. » et un bouton « Effacer la période ». | | |
| 7 | Cliquer « Effacer la période ». | Les champs sont vides, le focus est sur « Du », la liste complète revient. | | |
| 8 | Cliquer sur le titre d'une page. | La page s'ouvre. | | |
| 9 | Sur le document de plus de 50 pages, cliquer « Afficher la suite » (au clavier). | « Chargement… », puis les pages suivantes. Le focus reste sur le bouton ; à la dernière série, le bouton disparaît et le focus passe à la première nouvelle page. Les pages non datées sont toujours à la fin. | | |
| 10 | Couper le réseau (mode avion), regarder l'écran. | « Vous êtes hors connexion : la lecture dans le temps n'est pas disponible… » ; « Appliquer la période » est inactif. | | |
| 11 | Ouvrir l'adresse avec un identifiant de document inventé ou d'une autre organisation. | « Introuvable, ou vous n'y avez pas accès. » sans bouton « Réessayer ». | | |
| 12 | Au clavier, de la fin du lien retour à la liste. | Chaque champ, bouton et titre est atteint, le focus est visible. | | |
| 13 | Réduire la fenêtre à 375 px. | Les deux dates restent côte à côte, les titres longs se coupent sans déborder. | | |

## Remise en état

Rien à défaire : l'écran ne modifie rien.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 19/12/2026 | task/E8.3-front-timeline | | non jouée | Écrite avec la tâche ; couverte par `tests/timeline.test.tsx`. |
