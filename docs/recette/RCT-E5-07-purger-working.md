# RCT-E5-07 — Purger les fichiers inutilisés de `working`

| | |
|---|---|
| Tâche | E5.7b |
| Version minimale | `epic/E5-archiving` après fusion d'E5.7b |
| Durée | ~10 min |
| Règles vérifiées | INV-6, ADR 0038 |

## Objectif

Vérifier que la migration est passée, que la purge est désactivée par défaut et que les fichiers des brouillons restent lisibles.

## Prérequis

[RCT-E5-02](RCT-E5-02-archiver-une-page.md) jouée, et une page en construction avec une image.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `make dev` puis `make migrate` | Migration `e5_7b_private_working_purge` appliquée. | | |
| 2 | `docker exec kimoko-worker-default printenv WORKING_PURGE_ENABLED` | `false`. | | |
| 3 | Ouvrir l'image de la page en construction | L'image s'affiche. | | |
| 4 | `make audit-verify` | Chaînes intactes ; aucune entrée `WORKING_FILE_PURGED`. | | |

La suppression elle-même ne se joue pas à la main : un fichier n'est candidat qu'après 24 h ou 7 jours. Elle est couverte par `tests/integration/archiving/test_working_purge.py`.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 11/12/2026 | `task/E5.7b-working-purge` | Claude | non jouée | Démonstrations en pause |
