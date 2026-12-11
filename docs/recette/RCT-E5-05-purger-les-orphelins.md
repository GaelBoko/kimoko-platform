# RCT-E5-05 — Purger les objets orphelins de l'archive

| | |
|---|---|
| Tâche | E5.7a |
| Version minimale | `epic/E5-archiving` après fusion d'E5.7a |
| Durée | ~10 min |
| Règles vérifiées | INV-1, INV-6, ADR 0028, 0037 |

## Objectif

Vérifier que le compte de purge existe, que la tâche est désactivée par défaut et qu'une page archivée n'est pas touchée.

## Prérequis

[RCT-E5-02](RCT-E5-02-archiver-une-page.md) jouée (au moins une page archivée).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `make dev` | Les secrets `s3_orphan_sweeper_*` sont créés ; `minio-init` affiche « compte de service prêt : svc-orphan-sweeper » et « Object Lock vérifié ». | | |
| 2 | `docker compose -f infra/compose/docker-compose.yml ps worker-default` | Le worker est sain. | | |
| 3 | `docker exec kimoko-worker-default printenv ORPHAN_SWEEP_ENABLED` | `false`. | | |
| 4 | `make audit-verify` | Chaînes intactes ; aucune entrée `ORPHAN_PURGED`. | | |

La suppression elle-même ne se joue pas à la main : un objet n'est candidat qu'après 24 h. Elle est couverte par `tests/integration/storage/test_orphan_sweep.py` sur un MinIO réel.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 11/12/2026 | `task/E5.7-orphan-sweep` | Claude | non jouée | Démonstrations en pause |
