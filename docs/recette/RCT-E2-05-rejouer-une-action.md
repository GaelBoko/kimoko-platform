# RCT-E2-05 — Rejouer une action avec la même clé d'idempotence

| | |
|---|---|
| Tâche | E2.5 |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.5a |
| Durée | ~10 min |
| Règles vérifiées | API_SPECIFICATION §5.1 (`Idempotency-Key` : même réponse, `409 IDEMPOTENCY_KEY_REUSED`, clé mal formée `422`), DATABASE_DESIGN §13.3 et §13.6 (stockage dans la transaction de l'action, purge à 7 jours) |

## Objectif

Vérifier qu'une action renvoyée avec la même clé d'idempotence (cas d'une connexion faible : la
réponse s'est perdue, le client renvoie) ne s'exécute qu'une fois et rend la même réponse, et
qu'une clé réutilisée pour une autre requête est refusée.

> En E2.5a, l'action de démonstration est `POST /audit:verify` (clé acceptée, pas obligatoire).
> Le refus `428 IDEMPOTENCY_KEY_REQUIRED` concerne les actions critiques (archiver, sceller,
> publier…), qui arrivent à partir d'E5 : il est couvert par les tests automatisés en attendant.

## Prérequis

- [RCT-E2-04](RCT-E2-04-verifier-le-journal-depuis-l-api.md), prérequis : jeton `TA`
  (`admin@dev.local` avec second facteur), variables `A` et `M`, abréviations `DC`, `SQL`, `curl-A`.
- Stack migrée en `e2_5_private_idempotency_key` et `api` reconstruite
  (`$DC --profile tools build migrate api worker-default`, `$DC --profile tools run --rm migrate`,
  `$DC up -d --wait api worker-default`).
- Une clé : `K=$(python -c "import uuid; print(uuid.uuid4())")`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl-A -i -X POST -H "Idempotency-Key: $K" $A/audit:verify` | `202`, `location: /api/v1/audit/verifications/<id>` ; noter `R=<id>` | | |
| 2 | Relancer **exactement** la même commande | `202`, **même** `location` et même corps (même `id`, `"state":"pending"` : c'est la première réponse qui revient, même si le rapport est terminé depuis) | | |
| 3 | `$SQL "SELECT count(*) FROM app.audit_verification WHERE id = '$R'"` puis `$SQL "SELECT count(*) FROM app.audit_verification WHERE requested_at > now() - interval '5 minutes' AND kind = 'on_demand'"` | `1`, puis `1` : une seule vérification demandée malgré les deux envois | | |
| 4 | `curl-A -i -X POST -H "Idempotency-Key: $K" -H "Content-Type: application/json" -d '{}' $A/audit:verify` | `409`, `"code":"IDEMPOTENCY_KEY_REUSED"` : même clé, autre corps | | |
| 5 | `curl-A -i -X POST -H "Idempotency-Key: court" $A/audit:verify` | `422`, `"code":"VALIDATION_ERROR"`, champ `Idempotency-Key` | | |
| 6 | `curl-A -i -X POST $A/audit:verify` (sans clé) | `202` : la clé est acceptée ici, pas obligatoire | | |
| 7 | `$SQL "SELECT key, method_path, response_status, response_headers FROM app.idempotency_key"` (superutilisateur) | Une ligne : la clé `K`, `POST /api/v1/audit:verify`, `202`, `{"Location": "/api/v1/audit/verifications/<R>"}` ; **aucun jeton ni donnée personnelle** | | |
| 8 | Différer la purge : `$SQL "SELECT procrastinate.procrastinate_defer_jobs_v2(ARRAY[ROW('default', 'core.purge_idempotency_keys', 0, NULL, NULL, '{\"timestamp\": 0}'::jsonb, NULL, NULL)::procrastinate.procrastinate_job_to_defer_v2])"` puis, après 2 s, relancer l'étape 7 | La ligne est toujours là (moins de 7 jours) ; `docker logs kimoko-worker-default 2>&1 \| grep idempotency_keys_purged` montre `deleted=0` | | |

## Remise en état

Rien à faire : la clé disparaît d'elle-même à la purge du 8e jour (01:15).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 04/12/2026 | `task/E2.5a-idempotency-key` | Claude | non jouée | Démonstrations en pause ; comportement couvert par `tests/integration/core/test_idempotency.py` et `tests/integration/admin/test_audit_verify_api.py` |
