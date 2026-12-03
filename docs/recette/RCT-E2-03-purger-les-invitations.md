# RCT-E2-03 — Purger les invitations expirées (`identity.cleanup_invitations`)

| | |
|---|---|
| Tâche | E2.4b |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.4b |
| Durée | ~10 min |
| Règles vérifiées | ADR 0016 (validité des invitations), DATABASE_DESIGN §3.2 et §4.5 (purge sous RLS, organisation par organisation), DEPLOYMENT §19 (tâche quotidienne) |

## Objectif

Vérifier que le worker `worker-default` connaît la tâche quotidienne `identity.cleanup_invitations`,
qu'elle supprime une invitation en attente dont l'échéance est passée, et qu'elle garde les
invitations encore valides ; puis que la base refuse de supprimer une invitation valide, même
à la main avec le rôle applicatif.

> La tâche tourne chaque nuit à 01:00 UTC. Pour ne pas attendre, la recette la diffère à la main
> dans la file `default`. Les invitations de la recette sont insérées en SQL (superutilisateur,
> hors RLS) dans l'organisation principale `plateforme`.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée ; stack démarrée (`make dev`) et migrée
  (révision `e2_4_private_invitation_purge`), images `kimoko-backend:dev` reconstruites
  (`$DC --profile tools build migrate api worker-default`, puis `$DC up -d --wait worker-default`).
- Abréviations : `DC="docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml"`
  et `SQL="docker exec -u postgres kimoko-database psql -d kimoko_private -Atc"`.

## Données

| Valeur | Utilisation |
|---|---|
| `expiree@recette.invalid` | Invitation en attente, échue depuis un jour |
| `valide@recette.invalid` | Invitation en attente, valable encore un jour |

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `$SQL "SELECT task_name FROM procrastinate.procrastinate_periodic_defers WHERE task_name = 'identity.cleanup_invitations' LIMIT 1"` (après minuit UTC) ou `docker logs kimoko-worker-default 2>&1 \| head -3` | La tâche est connue du worker (aucune erreur au démarrage ; la première ligne périodique apparaît à 01:00 UTC). | | |
| 2 | Insérer deux invitations : `$SQL "INSERT INTO app.invitation (id, organization_id, email, subject, roles, created_at, expires_at) SELECT gen_random_uuid(), id, e, 'recette-' \|\| e, ARRAY['author'], now() - interval '20 days', now() + d * interval '1 day' FROM app.organization, (VALUES ('expiree@recette.invalid', -1), ('valide@recette.invalid', 1)) AS v(e, d) WHERE slug = 'plateforme'"` | `INSERT 0 2`. | | |
| 3 | Différer la tâche : `$SQL "SELECT procrastinate.procrastinate_defer_jobs_v2(ARRAY[ROW('default', 'identity.cleanup_invitations', 0, NULL, NULL, '{\"timestamp\": 0}'::jsonb, NULL, NULL)::procrastinate.procrastinate_job_to_defer_v2])"` | Un numéro de job. | | |
| 4 | Après 2 s : `$SQL "SELECT email FROM app.invitation WHERE email LIKE '%@recette.invalid'"` | Seule `valide@recette.invalid` reste. | | |
| 5 | `docker logs kimoko-worker-default 2>&1 \| grep invitations_purged` | Une ligne `invitations_purged` avec `deleted: 1` et l'identifiant de l'organisation, **sans adresse e-mail**. | | |
| 6 | Tenter de supprimer l'invitation valide avec le rôle applicatif : `$SQL "SET ROLE app_rw; SELECT set_config('app.current_org_id', (SELECT id::text FROM app.organization WHERE slug = 'plateforme'), false); DELETE FROM app.invitation WHERE email = 'valide@recette.invalid'"` | Erreur `invitation_not_expired`. | | |
| 7 | `$SQL "SELECT status, count(*) FROM procrastinate.procrastinate_jobs WHERE task_name = 'identity.cleanup_invitations' GROUP BY 1"` | Aucune ligne : le job réussi a été supprimé. | | |

## Remise en état

`$SQL "ALTER TABLE app.invitation DISABLE TRIGGER trg_invitation_purge_only; DELETE FROM app.invitation WHERE email = 'valide@recette.invalid'; ALTER TABLE app.invitation ENABLE TRIGGER trg_invitation_purge_only"`
(base de développement seulement), ou attendre son échéance : la purge de la nuit suivante la supprimera.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 03/12/2026 | `task/E2.4b-cleanup-invitations` | Claude | non jouée | Démonstrations en pause ; comportement couvert par `tests/integration/identity/test_invitation_cleanup.py` |
