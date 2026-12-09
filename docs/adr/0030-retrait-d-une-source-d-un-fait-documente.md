# 0030 — Un « fait documenté » d'origine IA ne perd jamais sa dernière page archivée

- Statut : accepté (08/12/2026)
- Date : 08/12/2026
- Tâche : E5.5
- Règles concernées : INV-7, ADR 0025

## Contexte

`trg_documented_fact_requires_source` (`DATABASE_DESIGN.md` §14) ne surveille que `block`. Retirer la citation (`block_source`) ou modifier la page visée par une source laisserait un bloc `ai` ou `human_ai` en « fait documenté » sans source archivée. Aucune IA n'écrit avant la phase 2.

## Décision

Tout retrait ou changement qui laisserait un tel bloc sans source vers une page archivée est **refusé** (`DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE`), dans le service et en base (contrainte différée sur `block`, `block_source` et `source`). La personne change d'abord le statut du bloc.

Supprimer le bloc ou le brouillon entier reste permis.

## Options écartées

- **Rétrograder automatiquement le statut** : le système déciderait à la place de la personne de ce qu'est le contenu.

## Conséquences (code, données, migration, réversibilité)

- Migration de E5.5 ; test d'invariant INV-7 par l'API et en SQL direct.
- **Non tranché** : le retrait exceptionnel (H-02, E12) d'une page archivée citée comme seule source. Un retrait imposé par la loi ne doit pas être bloqué ; à décider avec E12.
