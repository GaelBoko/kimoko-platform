# RCT-E13-02 — Contrôler l'intégrité des copies de l'archive

| | |
|---|---|
| Tâche | E13.2a |
| Version minimale | `task/E13.2a-fixity-sweep` |
| Durée | ~30 min |
| Règles vérifiées | INV-1, INV-5, INV-6, INV-11, DB-06, ADR 0092 |

## Objectif

Vérifier le contrôle d'intégrité quotidien des pages archivées et l'alerte en cas d'échec. Points contrôlés :

- la tâche `storage.fixity_sweep` est planifiée à 03:00 et peut être lancée à la main ;
- chaque fichier vérifié donne une ligne `fixity_check` et une entrée de journal ;
- un fichier altéré est détecté ; les `org_admin` et `archivist` sont alors notifiés ;
- les pages retirées sont sautées ;
- ni les journaux ni les notifications ne contiennent de contenu.

La réplique n'existe qu'avec E13.3. En développement, seule la copie principale est vérifiée. Le scénario « altérer la réplique » est couvert par les tests d'intégration ; il sera ajouté à cette fiche avec E13.3.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Ben (auteur) a au moins **deux pages archivées** contenant le texte `CANARI-RCT-E13-02` (parcours P3).
- Dans la même organisation, Chloé est `org_admin` et un autre membre est `archivist`.
- Raccourcis :
  - `SQL='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` ;
  - `CLI='docker exec kimoko-worker-default kimoko'`.

## Données

Fictives. Le texte `CANARI-RCT-E13-02` sert de canari.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `$SQL "SELECT name, cron FROM procrastinate.procrastinate_periodic_defers"` après quelques minutes de fonctionnement, ou `docker logs kimoko-worker-default \| grep fixity_sweep` le lendemain | La tâche `storage.fixity_sweep` est connue du worker (planification `0 3 * * *`). | | |
| 2 | `$CLI storage fixity-sweep --org <slug>` | Code de sortie `0`. Les journaux montrent `fixity_sweep_done` avec `copy_location=primary`, `pages=1` (lot du jour : `ceil(N/30)`), `failed=0`. | | |
| 3 | `$SQL "SELECT copy_location, outcome, count(*) FROM app.fixity_check GROUP BY 1, 2"` | Des lignes `primary` / `ok` : une par fichier de la page vérifiée (manifeste, PDF/A, fichiers des blocs). | | |
| 4 | Relancer l'étape 2 | Une **autre** page est vérifiée : celle qui ne l'a jamais été passe avant celle vérifiée à l'étape 2. | | |
| 5 | `$CLI storage fixity-sweep --org <slug> --all` | Code `0` ; `pages` égal au nombre de pages archivées. | | |
| 6 | `$CLI storage fixity-sweep --org <slug> --copy replica` | Code `2` : `copies not configured: replica` (pas de réplique en développement). | | |
| 7 | Altérer un objet (base de développement seulement). Clé : `$SQL "SELECT object_key FROM app.file_object WHERE role = 'archival_rendition' LIMIT 1"`. Puis, avec le compte racine de MinIO (la console est désactivée) : `docker exec kimoko-storage sh -c 'MC_HOST_root="http://$(cat /run/secrets/minio_root_user):$(cat /run/secrets/minio_root_password)@localhost:9000" sh -c "echo altere \| mc pipe root/kimoko-archive/<object_key>"'` (commande à ajuster si `mc` refuse) | L'objet a une nouvelle version. Object Lock interdit la suppression, pas l'ajout d'une version. | | |
| 8 | `$CLI storage fixity-sweep --org <slug> --page <id de cette page>` | Code `1`. `fixity_failed` (`outcome=mismatch` ou `unreadable`, `copy_location=primary`) dans les journaux. | | |
| 9 | `$SQL "SELECT operation, details FROM app.audit_log WHERE operation = 'FIXITY_FAILED'"` | Une entrée ; `details` ne contient que `outcome` et `copy_location`. `make audit-verify` reste vert. | | |
| 10 | Attendre la distribution de l'outbox (quelques secondes), puis `$SQL "SELECT user_id, kind, object_type, params FROM app.notification WHERE kind = 'fixity_failed'"` | Une notification pour Chloé et une pour l'archiviste, aucune pour Ben. `params` = `{"copy_location": "primary"}`. Le texte affiché dans la PWA arrive avec le front (E13.1). | | |
| 11 | `docker logs kimoko-worker-default \| grep fixity_alert` | Une ligne de niveau `error` avec `organization_id`, `file_id`, `copy_location`, `event_id` : identifiants seulement. | | |
| 12 | Page retirée (si E12.4 est disponible) : `$CLI storage fixity-sweep --org <slug> --page <id d'une page retirée>` | Code `0` ; `skipped=1`, aucune nouvelle ligne `fixity_check`. | | |
| 13 | Désactiver : `FIXITY_SWEEP_ENABLED=false` dans `infra/compose/.env`, `make dev`, puis forcer la tâche (comme pour RCT-E12-06, étape 2, avec `storage.fixity_sweep` sur la file `fixity`) | `fixity_sweep_disabled` dans les journaux ; aucune ligne `fixity_check` ajoutée. Remettre `true` ensuite. | | |
| 14 | Canaris : `docker logs kimoko-worker-default`, `$SQL "SELECT payload FROM app.outbox_event WHERE event_type = 'FixityFailed'"` | Aucune occurrence de `CANARI-RCT-E13-02`. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. L'objet altéré à l'étape 7 ne peut pas être supprimé (Object Lock) ; la remise à zéro des volumes l'efface.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E13.2a-fixity-sweep | | non jouée | Écrite avec la tâche (démos en pause). |
