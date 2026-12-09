# RCT-E4-12 — « Éditeur de page » : titre, date, section, auteur, conflit de version (P2)

| | |
|---|---|
| Tâche | E4.7c |
| Version minimale | `epic/E4-front` après fusion d'E4.7c ; image `web` reconstruite (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P2, API-03 |

## Objectif

Décrire une page en construction, et voir qu'une modification concurrente n'est pas écrasée.

## Prérequis

[RCT-E4-11](RCT-E4-11-atelier.md) jouée : un document de l'auteur A avec au moins une page en construction.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Dans l'atelier, cliquer le titre d'une page | L'éditeur s'ouvre : titre et « En construction » ; « Fiche de la page » est repliée et résume la date (« Non datée »), la section et l'auteur. Ouvrir la fiche : titre, précision de la date, section, auteur. | | |
| 2 | Précision « Année », début `1958`, section `Chapitre 1`, auteur `Collecte`, « Enregistrer » | « Modifications enregistrées. » ; l'atelier affiche la section et `1958`. | | |
| 3 | Précision « Décennie », début `1955`, « Enregistrer » | L'atelier affiche « années 1950 ». | | |
| 4 | Précision « Mois », début `1958-03`, fin `1958-01` | « Enregistrer » reste désactivé. | | |
| 5 | Ouvrir la même page dans deux onglets ; enregistrer un titre dans le premier, puis un autre dans le second | Le second annonce qu'une autre modification a été enregistrée, garde la saisie et propose de recharger. | | |
| 6 | « Retour à l'atelier » | L'atelier du document, avec les nouvelles valeurs. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.7c-page-editor` | Claude | non jouée | Démonstrations en pause ; couvert par `apps/web/tests/pageEditor.test.tsx` (API simulée) |
