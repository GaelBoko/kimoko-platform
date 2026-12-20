# RCT-E8-08 — Lier un document à sa suite depuis l'application

| | |
|---|---|
| Tâche | E8.4 (front) |
| Version minimale | Front de la branche `task/E8.4-front-continuation` ; back-end avec E8.4 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | DOM-02, H-10, DB-23, INV-4, INV-5 |

## Objectif

Déclarer, à l'écran, qu'un document continue un autre, lire « Suite de » et « Suivi par » avec un lien vers chaque voisin, et voir les refus clairs (boucle, cible illisible, document scellé).

## Scénario en bref

Tu es l'auteur Ben. Tu as trois documents : A, B et C. Tu déclares B suite de A, puis C suite de B. Tu essaies ensuite de faire de A la suite de C : l'application refuse la boucle. Enfin tu scelles A et constates qu'il peut encore être continué, mais que son propre lien ne se modifie plus.

## Mots utilisés dans cette fiche

- **Suite de** : le document que celui-ci continue (son prédécesseur).
- **Suivi par** : les documents qui continuent celui-ci. Il peut y en avoir plusieurs.
- **Boucle** : une chaîne qui revient à son point de départ, refusée.

## Se connecter

Comme dans [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) : compte `author@dev.local`, mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement). Puis **« Mes documents »**.

## Prérequis

- `make dev`, `make seed`.
- Trois documents de Ben, A, B et C (voir [RCT-E4-20](RCT-E4-20-inviter-un-contributeur-dans-l-atelier.md) pour en créer).

## Étapes

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir A. | Aucune section « Suite de » ni « Suivi par ». | | |
| 2 | Ouvrir B, « Modifier le document ». | Un champ « Suite de (document que celui-ci continue) », sur « Aucun… ». B n'est pas dans la liste. | | |
| 3 | Choisir A, « Enregistrer ». | « Modifications enregistrées. » La section « Suite de » affiche un lien vers A. | | |
| 4 | Cliquer sur le lien vers A. | A s'ouvre, avec « Suivi par » : un lien vers B. | | |
| 5 | Sur C, choisir B comme « Suite de », enregistrer. | Sur B : « Suivi par » liste C. | | |
| 6 | Sur A, choisir C comme « Suite de », « Enregistrer ». | Message : « Ce lien referme une boucle… ». Rien n'est enregistré ; A garde « Aucun ». | | |
| 7 | Sur C, choisir aussi A comme « Suite de », puis revenir sur A. | A est « Suivi par » B et C, listés du plus ancien au plus récent (deux liens). | | |
| 8 | Sur B, remettre « Aucun », enregistrer. | La section « Suite de » disparaît de B. | | |
| 9 | Sceller A (document vide de brouillons), ouvrir B et choisir A comme « Suite de ». | Accepté : un document scellé peut être continué. | | |
| 10 | Ouvrir A (scellé), « Modifier le document ». | Aucun champ « Suite de » : le lien d'un scellé est figé. Seule la visibilité interne se change. | | |
| 11 | Avec Ada (autre auteur, document de Ben en visibilité restreinte), ouvrir un document qui suit un document de Ben. | « Suite de » n'apparaît pas : un voisin illisible ne se montre jamais. | | |
| 12 | Au clavier : Tab jusqu'au champ « Suite de », flèches, Entrée ; Tab jusqu'à un lien voisin, Entrée. | Focus visible ; le voisin s'ouvre. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 20/12/2026 | task/E8.4-front-continuation | | non jouée | Écrite avec la tâche ; couverte par `tests/continuation.test.tsx`. |
