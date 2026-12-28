# RCT-E12-06 — Relever les signalements vers l'organisation

| | |
|---|---|
| Tâche | E12.2a2 |
| Version minimale | `main` après fusion d'E12.2a2 |
| Durée | ~30 min |
| Règles vérifiées | ARCH-07, INV-3, INV-5, INV-6, H-12, DB-13, ADR 0086 |

## Objectif

Vérifier que le publisher relève les signalements déposés par les visiteurs (RCT-E12-05) et les remet à l'organisation. Points contrôlés :

- le contact est scellé par la clé de l'organisation (DB-13) ;
- l'historique, le journal et la notification des `org_admin` sont écrits ;
- la relève est rejouable sans doublon ;
- les autres organisations ne voient pas le signalement (RLS) ;
- ni le message ni le contact n'apparaissent dans un journal.

Le traitement (liste, résolution) relève d'E12.2b.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Alembic privé à `e12_2a_private_publication_report`, public à `e12_2a_public_incoming_report`.
- Chloé est `org_admin` de l'organisation de Ben (auteur).
- Un signalement déposé selon RCT-E12-05, étape 3 : publication `<org>/<slug>`, page `N`, motif `error`, message `MSG-RCT-E12-05`, contact `visiteur@example.org`.
- Raccourcis :
  - `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` ;
  - `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.

## Données

Fictives. Le message `MSG-RCT-E12-05` et le contact `visiteur@example.org` servent de canaris.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `$SQL_PUB "SELECT id, reason FROM pub.incoming_report"` | Une ligne ; noter son `id`. | | |
| 2 | Attendre la relève (au plus 5 min) ou la forcer : `$SQL_PRIV "SELECT procrastinate.procrastinate_defer_jobs_v2(ARRAY[ROW('publication', 'publication.collect_incoming_reports', 0, NULL, NULL, '{\"timestamp\": 0}'::jsonb, NULL, NULL)::procrastinate.procrastinate_job_to_defer_v2])"` | Le job est `succeeded` (`procrastinate.procrastinate_jobs`). `pub.incoming_report` est vide. | | |
| 3 | `$SQL_PRIV "SELECT id, reason, public_page_number, message, reporter_contact_enc IS NOT NULL AS sealed, handled_at FROM app.publication_report"` | Une ligne, avec le même `id` qu'à l'étape 1. Motif `error`, numéro `N`, message en clair, contact scellé, `handled_at` nul. | | |
| 4 | `$SQL_PRIV "SELECT encode(reporter_contact_enc, 'escape') FROM app.publication_report"` | Le texte `visiteur@example.org` n'apparaît pas (contact chiffré, DB-13). | | |
| 5 | `$SQL_PRIV "SELECT event, details FROM app.publication_history WHERE event = 'REPORTED'"` | Une ligne. `details` contient `report_id`, `reason`, `public_page_number`, `has_message: true` et `has_contact: true`, sans message ni contact. | | |
| 6 | `$SQL_PRIV "SELECT operation, actor_system, object_type, details FROM app.audit_log WHERE operation = 'PUBLICATION_REPORTED'"` | Une ligne, acteur `system:publication-reports`, objet `publication_report`. Les champs sont ceux de l'historique plus `publication_id`, sans message ni contact. `make audit-verify` reste vert. | | |
| 7 | `$SQL_PRIV "SELECT user_id, kind, params FROM app.notification WHERE kind = 'publication_reported'"` | Une notification par `org_admin` (Chloé), aucune pour Ben. `params` ne contient que `reason` et `publication_id`. Le texte affiché dans la PWA arrive avec le front. | | |
| 8 | Rejouer la relève (étape 2) | Rien de plus : une seule ligne privée, une seule notification. | | |
| 9 | Ligne orpheline (base de développement) : `$SQL_PUB "INSERT INTO pub.incoming_report (id, publication_id, reason) VALUES (gen_random_uuid(), gen_random_uuid(), 'other')"`, puis forcer la relève | La ligne publique est supprimée et aucune ligne `publication_report` n'est créée. `docker logs kimoko-worker-publisher` : `incoming_report_dropped` (identifiants seulement), puis `incoming_reports_collected` avec `dropped=1`. | | |
| 10 | Canaris : `docker logs kimoko-worker-publisher` et `docker logs kimoko-api` | Aucune occurrence de `MSG-RCT-E12-05` ni de `visiteur@example.org`. Le publisher ne journalise que des nombres et des identifiants. | | |
| 11 | Base privée avec le rôle `app_rw`, `SET LOCAL app.current_org_id = '<autre organisation>'`, puis `SELECT count(*) FROM app.publication_report` | `0` (RLS, INV-5). | | |
| 12 | `app_rw` : `DELETE FROM app.publication_report`, puis `UPDATE app.publication_report SET message = 'x'` | `permission denied` dans les deux cas. Seules les colonnes de traitement sont modifiables. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.2a2-collect-reports | | non jouée | Écrite avec la tâche (démos en pause). |
