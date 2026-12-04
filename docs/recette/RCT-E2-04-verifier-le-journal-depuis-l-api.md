# RCT-E2-04 — Vérifier le journal depuis l'API et consulter le rapport

| | |
|---|---|
| Tâche | E2.2b |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.2b2 |
| Durée | ~15 min |
| Règles vérifiées | INV-6 (journal vérifiable), INV-5 (rapport invisible hors de sa chaîne), SEC-01 (second facteur), API_SPECIFICATION §8.11 et §8.12 (`202` + `Location`), DEPLOYMENT §19 (vérification quotidienne à 02:00) |

## Objectif

Vérifier qu'un administrateur d'organisation demande la vérification de la chaîne du journal de
son organisation, reçoit `202` avec l'adresse du rapport, et lit ce rapport `pending` puis
`completed` une fois le worker passé. Vérifier aussi la même chose pour la chaîne technique
`platform` avec l'exploitant de plateforme, les refus (auteur, absence de second facteur, en-tête
d'organisation sur une route de plateforme) et la tâche quotidienne `audit.verify_chain`.

> La vérification s'exécute dans `worker-default` (handler `admin.on_audit_verification_requested`).
> Un rapport terminé ne change plus. La consultation à l'écran arrive avec E13.1.

## Prérequis

- [RCT-E1-05](RCT-E1-05-gerer-les-membres.md), section « Obtenir les jetons » : jetons `TA`
  (`admin@dev.local`, **avec** second facteur ; il est `org_admin` de `plateforme` et
  `platform_operator`) et `TU` (`author@dev.local`), variables `A` et `M`.
- Stack démarrée et migrée (révision `e2_2b_private_audit_verification`), images
  `kimoko-backend:dev` reconstruites (`$DC --profile tools build migrate api worker-default`,
  `$DC --profile tools run --rm migrate`, puis `$DC up -d --wait api worker-default`).
- Abréviations : `DC="docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml"`,
  `SQL="docker exec -u postgres kimoko-database psql -d kimoko_private -Atc"`, `curl-A` et `curl-U`
  comme dans RCT-E1-05 (avec `X-Organization-Id: $M`).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl-A -i -X POST $A/audit:verify` | `202` ; en-tête `location: /api/v1/audit/verifications/<id>` ; corps `"chain":"organization"`, `"kind":"on_demand"`, `"state":"pending"` (ou déjà `completed` si le worker a été plus rapide), `requested_by` = identifiant de l'administrateur | | |
| 2 | Noter `R=<id>` puis, après 2 s : `curl-A $A/audit/verifications/$R` | `200` ; `"state":"completed"`, `"result":"valid"`, `entries_checked` = `last_seq` = nombre d'entrées de la chaîne, `broken_seq` et `reason` à `null` | | |
| 3 | `$SQL "SELECT operation, details->>'verification_id', details->>'result' FROM app.audit_log WHERE operation = 'AUDIT_CHAIN_VERIFIED' ORDER BY occurred_at DESC LIMIT 1"` | `AUDIT_CHAIN_VERIFIED`, l'identifiant `R`, `valid` : le rapport et l'entrée de journal vont ensemble | | |
| 4 | `curl-U -i -X POST $A/audit:verify` puis `curl-U -i $A/audit/verifications/$R` | `403`, `"code":"FORBIDDEN_ACTION"` les deux fois : un auteur ne vérifie ni ne lit les rapports | | |
| 5 | Avec un jeton de l'administrateur **sans** second facteur (s'il en a un d'avant l'enrôlement, sinon passer) : `POST $A/audit:verify` | `403`, `"code":"MFA_REQUIRED"` | | |
| 6 | `curl -s -i -X POST -H "Authorization: Bearer $TA" $A/platform/audit:verify` (**sans** `X-Organization-Id`) | `202` ; `location: /api/v1/platform/audit/verifications/<id>` ; `"chain":"platform"` | | |
| 7 | Noter `P=<id>`, après 2 s : `curl -s -H "Authorization: Bearer $TA" $A/platform/audit/verifications/$P` | `200`, `"state":"completed"`, `"result":"valid"` | | |
| 8 | `curl -s -i -X POST -H "Authorization: Bearer $TA" -H "X-Organization-Id: $M" $A/platform/audit:verify` | `422`, `"code":"VALIDATION_ERROR"`, champ `X-Organization-Id` : une route de plateforme refuse l'en-tête | | |
| 9 | `curl-A -i $A/audit/verifications/$P` puis `curl -s -i -H "Authorization: Bearer $TA" $A/platform/audit/verifications/$R` | `404` les deux fois : un rapport n'est lisible que dans sa chaîne | | |
| 10 | `curl-U -i -X POST $A/platform/audit:verify` (sans l'en-tête, avec `TU`) | `403`, `"code":"FORBIDDEN_ACTION"` : pas de rôle de plateforme | | |
| 11 | Différer la tâche quotidienne : `$SQL "SELECT procrastinate.procrastinate_defer_jobs_v2(ARRAY[ROW('default', 'audit.verify_chain', 0, NULL, NULL, '{\"timestamp\": 0}'::jsonb, NULL, NULL)::procrastinate.procrastinate_job_to_defer_v2])"` | Un numéro de job | | |
| 12 | Après 2 s : `$SQL "SELECT chain_id, kind, state, result FROM app.audit_verification WHERE kind = 'scheduled' ORDER BY requested_at DESC"` (superutilisateur : toutes les chaînes) | Une ligne `scheduled`, `completed`, `valid` par organisation et une pour `platform` | | |
| 13 | `docker logs kimoko-worker-default 2>&1 \| grep audit_chain_verified \| tail -3` | Lignes `audit_chain_verified` avec `chain_id`, `verification_id`, `entries_checked`, **sans contenu ni donnée personnelle** | | |

## Variante : chaîne altérée

Jouer l'altération de [RCT-E2-01](RCT-E2-01-verifier-le-journal.md) (base de développement
seulement), puis l'étape 1 : le rapport passe à `"result":"broken"` avec `broken_seq` (le `seq`
altéré) et `reason`, et le worker écrit une ligne `audit_chain_broken` de niveau `error`.
Remettre la base en état comme indiqué dans RCT-E2-01.

## Remise en état

Rien à faire : les rapports et les entrées `AUDIT_CHAIN_VERIFIED` font partie de l'historique et
restent (un rapport terminé ne peut plus changer).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 04/12/2026 | `task/E2.2b2-verify-endpoints` | Claude | non jouée | Démonstrations en pause ; comportement couvert par `tests/integration/admin/test_audit_verify_api.py` et `test_audit_verification.py` |
