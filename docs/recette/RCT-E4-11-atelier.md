# RCT-E4-11 — « Atelier » : ajouter, déplacer et supprimer des pages en construction (P2)

| | |
|---|---|
| Tâche | E4.7b |
| Version minimale | `epic/E4-front` après fusion d'E4.7b ; image `web` reconstruite (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P2, H-07, R1, DOM-12, API-03 |

## Objectif

Préparer les pages d'un document depuis l'application.

## Prérequis

[RCT-E4-10](RCT-E4-10-mes-documents.md) jouée : un document en construction de l'auteur A.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Avec A, ouvrir le document | Section « Atelier », « Aucune page en construction visible. » | | |
| 2 | Ajouter les pages `A`, `B`, `C` | Elles apparaissent à la fin, dans l'ordre ; le champ se vide. | | |
| 3 | Au clavier (Tab puis Entrée), « Monter » la page `C` deux fois | Ordre `C`, `A`, `B` ; la position est annoncée ; le bouton garde le focus. | | |
| 4 | Recharger la page, se reconnecter, rouvrir le document | L'ordre est conservé. | | |
| 5 | « Supprimer » la page `A`, « Annuler » dans le dialogue, puis recommencer et « Supprimer la page » | Rien à l'annulation ; la page disparaît à la confirmation. | | |
| 6 | Se connecter avec B | Le document n'apparaît pas dans « Tous les lisibles » ; aucune page n'est visible. | | |

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.7b-workshop` | Claude | non jouée | Démonstrations en pause ; couvert par `apps/web/tests/workshop.test.tsx` (API simulée) |
