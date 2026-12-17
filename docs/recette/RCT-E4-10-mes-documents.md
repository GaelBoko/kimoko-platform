# RCT-E4-10 — « Mes documents » : lister, créer, modifier (P1)

| | |
|---|---|
| Tâche | E4.7a |
| Version minimale | `epic/E4-front` après fusion d'E4.7a ; image `web` reconstruite (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P1, R1, DOM-12, API-03, API-04 |

## Objectif

Créer un document depuis l'application, le retrouver dans « Mes documents », le modifier, et voir qu'une modification concurrente n'est pas écrasée.

## Prérequis

[RCT-E1-04](RCT-E1-04-connexion-application.md) jouée : application ouverte sur `https://app.kimoko.localhost`, deux comptes auteurs A et B de la même organisation.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Connecté avec A, cliquer « Mes documents » | Liste (ou « Vous n'avez pas encore de document… »), filtres « Afficher », « État », « Trier par », recherche. | | |
| 2 | « Nouveau document », titre `Recette marché`, « Créer le document » | La fiche du document s'ouvre : « En construction ». | | |
| 3 | Revenir à la liste, chercher `marché` | Le document est listé ; avec « Tous les lisibles », il porte « Vous en êtes l'auteur ». | | |
| 4 | Ouvrir le document, « Modifier le document », changer la description, « Enregistrer » | « Modifications enregistrées. » ; la description s'affiche. | | |
| 5 | Ouvrir le même document dans un second onglet, « Modifier le document » dans les deux. Enregistrer un titre dans l'onglet 1, puis un autre dans l'onglet 2 | L'onglet 2 annonce qu'une autre modification a été enregistrée ; sa saisie reste affichée ; « Recharger la version actuelle » montre le titre de l'onglet 1. | | |
| 6 | Se connecter avec B, « Mes documents », « Tous les lisibles » | Le document de A (en construction) n'apparaît pas (R1, DOM-12). | | |
| 7 | La liste affichée, arrêter l'API (`docker compose stop api`), changer « Trier par » puis revenir au tri précédent ; relancer l'API, « Réessayer » | Un message avec « Réessayer » s'affiche au-dessus de la liste conservée ; après « Réessayer », le message disparaît et la liste est relue. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.7a-my-documents` | Claude | non jouée | Démonstrations en pause ; couvert par `apps/web/tests/documents.test.tsx` (API simulée) |
