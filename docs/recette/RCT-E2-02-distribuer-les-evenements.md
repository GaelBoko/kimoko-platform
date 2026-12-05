# RCT-E2-02 — Distribuer les événements de l'outbox (worker-default)

| | |
|---|---|
| Tâche | E2.3b |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.3b2 |
| Durée | ~10 min |
| Règles vérifiées | ARCH-04 (distribution unique), DB-21 (seuls les événements distribués sont purgés), ARCHITECTURE §9.2 (réveil par `NOTIFY` et toutes les 2 s) |

## Objectif

Vérifier que le conteneur `worker-default` démarre avec la stack, qu'il distribue les événements
écrits dans l'outbox (au réveil `NOTIFY` ou, au plus tard, au passage périodique de 2 s), qu'un
événement écrit pendant que le worker est arrêté est distribué à son redémarrage, et que les jobs
réussis ne s'accumulent pas.

> Aucun module n'émet encore d'événement métier ni n'y est abonné (premiers en E3) : l'événement
> de la recette est inséré à la main et n'a pas d'abonné ; il est seulement marqué distribué.
> L'exécution d'un handler est couverte par `tests/integration/core/test_dispatcher.py`.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée ; stack démarrée (`make dev`) et migrée
  (`make migrate`, révision `e2_3b_private_procrastinate`), image `kimoko-backend:dev` reconstruite.
- Une console dans le dossier du dépôt. Abréviations utilisées ci-dessous :
  `DC="docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml"` et
  `SQL="docker exec -u postgres kimoko-database psql -d kimoko_private -Atc"`.

## Données

| Valeur | Utilisation |
|---|---|
| `RecetteProbe` | Type d'événement inséré à la main, sans abonné |
| `system:recette` | Acteur système de l'événement |

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `docker ps --filter name=kimoko-worker-default --format '{{.Status}}'` | `Up … (healthy)` après 20 s : la sonde `kimoko worker-healthcheck` lit le fichier de battement (DEP-04). | | |
| 2 | `docker logs kimoko-worker-default 2>&1 \| head -3` | Ligne `worker_starting` avec `"queues": ["default", "outbox", "fixity"]`. Ensuite, aucune ligne par passage du dispatcher (journaux de Procrastinate limités aux avertissements). | | |
| 3 | Sept fois, à une seconde d'intervalle : `$SQL "SELECT max(defer_timestamp) FROM procrastinate.procrastinate_periodic_defers WHERE task_name = 'core.dispatch_outbox'"` | Les valeurs augmentent de **2** en 2 : le passage de secours a lieu toutes les 2 s. | | |
| 4 | Écrire un événement : `$SQL "INSERT INTO app.outbox_event (id, actor_system, event_type, aggregate_type, aggregate_id, payload) VALUES (gen_random_uuid(), 'system:recette', 'RecetteProbe', 'recette', gen_random_uuid(), '{}') RETURNING id"` | Un identifiant s'affiche. | | |
| 5 | Aussitôt : `$SQL "SELECT event_type, dispatched_at IS NOT NULL, attempts FROM app.outbox_event WHERE event_type = 'RecetteProbe'"` | `RecetteProbe\|t\|0` en moins de 2 s : l'événement est distribué (aucun job, pas d'abonné). | | |
| 6 | `$DC stop worker-default`, puis rejouer l'étape 4 | Un nouvel identifiant. | | |
| 7 | Rejouer la requête de l'étape 5 | Une ligne `t`, une ligne `f` : sans worker, l'événement reste en attente, rien n'est perdu. | | |
| 8 | Tenter de supprimer l'événement en attente : `$SQL "SET ROLE app_rw; DELETE FROM app.outbox_event WHERE event_type = 'RecetteProbe' AND dispatched_at IS NULL"` | Erreur `outbox_pending` : un événement non distribué n'est jamais supprimé (DB-21). | | |
| 9 | `$DC start worker-default`, attendre 5 s, rejouer l'étape 5 | Les deux lignes valent `t` : le worker distribue au démarrage ce qui a été écrit pendant son absence. | | |
| 10 | `$SQL "SELECT status, count(*) FROM procrastinate.procrastinate_jobs GROUP BY 1"` | Au plus une ligne `todo\|1` (passage en attente) ; aucun job `succeeded` : les jobs réussis sont supprimés. | | |

## Remise en état

Les événements de la recette sont distribués ; la purge quotidienne (`core.purge_outbox`, 01:30
UTC) les supprimera après 90 jours. Rien d'autre à faire.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 03/12/2026 | `task/E2.3b2-worker-compose` | Claude | partielle | Démonstrations en pause ; étapes 1 à 5 vérifiées pendant le développement (cadence de 2 s, journaux silencieux, événement distribué 58 ms après l'écriture, donc par `NOTIFY`), 6 à 10 non jouées |
