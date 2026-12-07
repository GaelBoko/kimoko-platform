# RCT-E4-16 — « Éditeur de page » : ouvrir un fichier et modifier sa légende

| | |
|---|---|
| Tâche | E4.7e |
| Version minimale | `epic/E4-front` après fusion d'E4.7e ; `api`, `worker` et `web` reconstruits (`make dev`) |
| Durée | ~10 min |
| Règles vérifiées | SEC-10, API-03 |

## Objectif

Rouvrir l'original par un lien court et corriger une légende sans écraser une autre modification.

## Prérequis

[RCT-E4-14](RCT-E4-14-ajouter-un-fichier.md) jouée.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | « Préparer l'ouverture du fichier 1 » | Un lien « Ouvrir le fichier 1 (lien valable 60 secondes) » remplace le bouton et reçoit le focus. | | |
| 2 | Suivre le lien | L'original s'ouvre ou se télécharge. | | |
| 3 | Attendre plus d'une minute | Le bouton revient. | | |
| 4 | Modifier la légende, « Enregistrer la légende du bloc 1 » | La légende est conservée après rechargement ; le bouton redevient inactif. | | |
| 5 | Vérifier le journal (`org_admin`) | Une entrée `FILE_ACCESSED` par lien demandé. | | |

## Limites connues

- Pas de vignette ni de lecture dans la page : elles viendront avec la refonte de l'éditeur.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.7e-file-blocks` | Claude | non jouée | Couvert par `apps/web/tests/fileBlocks.test.tsx` et `upload.test.ts` (API et stockage simulés) ; jamais essayé contre le vrai stockage |
