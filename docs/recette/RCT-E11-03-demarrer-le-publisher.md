# RCT-E11-03 — Démarrer le publisher et vérifier ses accès à la zone publique

| | |
|---|---|
| Tâche | E11.3a |
| Version minimale | `main` après fusion d'E11.3a |
| Durée | ~15 min |
| Règles vérifiées | INV-3, DEP-09, DEP-12, ADR 0003, ADR 0071 |

## Objectif

Vérifier, sans publier encore (la publication d'une demande arrive en E11.3b), que le conteneur `kimoko-worker-publisher` démarre et reste sain. Il doit être le seul à porter les identifiants d'écriture de la zone publique, et s'arrêter quand il ne peut pas écrire dans la zone publique. La colonne `public_representation.block_id` doit aussi exister.

## Prérequis

- `make dev` démarré et `make migrate` passé.
- Dans `infra/compose/`, toutes les commandes `docker compose` se lancent avec le fichier `.env` de dev.
- `PUBLIC_CACHE_PURGE_URL` reste vide : aucun cache n'est déployé (ADR 0071).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `docker ps --filter name=kimoko-worker-publisher --format "{{.Status}}"` | `Up … (healthy)` après une trentaine de secondes. | | |
| 2 | `docker logs kimoko-worker-publisher` | Ligne `worker_starting` avec la file `publication` ; aucune erreur. | | |
| 3 | `docker exec -u postgres kimoko-database psql -d kimoko_public -c "SELECT usename, datname FROM pg_stat_activity WHERE application_name = 'kimoko-publisher'"` | Au moins une ligne `publisher_writer`, `kimoko_public`. | | |
| 4 | `docker inspect kimoko-worker-publisher --format "{{json .NetworkSettings.Networks}}"` | Réseaux `…_private` et `…_public` seulement, pas `private-internal` ; aucune variable `CLAMAV_*` dans `docker inspect … --format "{{json .Config.Env}}"`. | | |
| 5 | `docker inspect kimoko-public-api --format "{{json .Config.Env}}"` | Aucune variable `PUBLIC_DATABASE_WRITER_*`, `S3_PUBLIC_WRITER_*`, `PUBLIC_CACHE_PURGE_URL`, ni aucune variable `PRIVATE_*` (INV-3). | | |
| 6 | `docker inspect` des conteneurs `kimoko-api`, `kimoko-worker-default` et `kimoko-worker-ingest` | Aucun ne porte `PUBLIC_DATABASE_WRITER_*` ni `S3_PUBLIC_WRITER_*`. | | |
| 7 | `docker compose run --rm -e PUBLIC_DATABASE_WRITER_URL= worker-publisher` | Le conteneur s'arrête aussitôt sur une ligne `configuration_error` qui nomme `PUBLIC_DATABASE_WRITER_URL`, sans afficher aucune valeur secrète. | | |
| 8 | `docker compose run --rm -e KIMOKO_STORAGE_BUCKET_PUBLIC=bucket-absent worker-publisher` | Le conteneur s'arrête au démarrage (bucket introuvable) sans prendre de tâche. | | |
| 9 | `docker exec -u postgres kimoko-database psql -d kimoko_private -c "\d app.public_representation"` | Colonne `block_id uuid` (NULL permis), contrainte `fk_public_representation_block`, index `ix_public_representation_block`. | | |
| 10 | `docker exec -u postgres kimoko-database psql -d kimoko_private -c "SELECT version_num FROM alembic_version"` | `e11_3a_private_repr_block`. | | |

## Remise en état

Rien à remettre : les étapes 7 et 8 lancent des conteneurs jetables (`--rm`), et le service `worker-publisher` de la stack n'est pas modifié.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 23/12/2026 | task/E11.3a-publisher-zone | non jouée | Écrite avec la tâche (démos en pause). |
