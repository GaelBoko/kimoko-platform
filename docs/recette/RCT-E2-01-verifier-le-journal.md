# RCT-E2-01 — Vérifier la chaîne du journal et détecter une altération

| | |
|---|---|
| Tâche | E2.2a |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.2a |
| Durée | ~10 min |
| Règles vérifiées | INV-6, R20, critère ⛔ d'E2 « toute modification manuelle d'une entrée est détectée par `verify_chain` » |

## Objectif

Vérifier que la commande `kimoko audit verify` recalcule les chaînes du journal (une par
organisation et la chaîne `platform`), qu'elle inscrit le résultat dans le journal, et qu'une
entrée modifiée à la main, même par le propriétaire des tables, est détectée au bon numéro
(`seq`).

> La vérification à la demande depuis l'API (`POST /audit:verify`) et la vérification
> quotidienne sont dans [RCT-E2-04](RCT-E2-04-verifier-le-journal-depuis-l-api.md) ; la consultation du journal à l'écran arrive avec E13.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) jouée ; stack démarrée (`make dev`) et migrée
  (`make migrate`) sur la version indiquée, image `api` reconstruite.
- Installation amorcée ([RCT-E1-02](RCT-E1-02-amorcer-installation.md)) : l'amorçage écrit au
  moins trois entrées dans la chaîne de l'organisation `plateforme` et une dans `platform`.
- Une console dans le dossier du dépôt. Abréviation utilisée ci-dessous :
  `DC="docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml"`.

## Données

| Valeur | Utilisation |
|---|---|
| `plateforme` | Slug de l'organisation principale (défaut de `make bootstrap`) |
| `{"recette": 1}` | Clé ajoutée à la main dans l'entrée n° 2 (altération simulée) |

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `make audit-verify` | Code de sortie 0. Une ligne `audit_chain_verified` par organisation et une pour `platform`, avec `entries_checked` et `last_seq`. | | |
| 2 | `make audit-verify AUDIT_ARGS="--org plateforme"` | Code 0. `entries_checked` vaut le `last_seq` de l'étape 1 **plus 1** : la vérification précédente a elle-même été inscrite dans la chaîne. | | |
| 3 | Ouvrir une console SQL : `$DC exec postgres psql -U postgres -d kimoko_private`, puis `SET ROLE app_owner;` | Invite `kimoko_private=>`. | | |
| 4 | Lire la fin de la chaîne : `BEGIN; SELECT set_config('app.current_org_id', (SELECT id::text FROM app.organization WHERE slug = 'plateforme'), true); SELECT seq, operation, actor_system, details FROM app.audit_log ORDER BY seq DESC LIMIT 3; COMMIT;` | Dernière entrée : `AUDIT_CHAIN_VERIFIED`, `system:audit-verify`, `details` = `{"result": "valid", …}`. | | |
| 5 | Tenter une modification sans lever le trigger : `BEGIN; SELECT set_config('app.current_org_id', (SELECT id::text FROM app.organization WHERE slug = 'plateforme'), true); UPDATE app.audit_log SET details = details \|\| '{"recette": 1}' WHERE seq = 2;` | Erreur `append_only` : même le propriétaire ne peut pas modifier le journal. Taper `ROLLBACK;`. | | |
| 6 | Altérer l'entrée n° 2 en levant le trigger (ce que ferait un administrateur malveillant de la base) : `BEGIN; ALTER TABLE app.audit_log DISABLE TRIGGER trg_a_append_only; SELECT set_config('app.current_org_id', (SELECT id::text FROM app.organization WHERE slug = 'plateforme'), true); UPDATE app.audit_log SET details = details \|\| '{"recette": 1}' WHERE seq = 2; ALTER TABLE app.audit_log ENABLE TRIGGER trg_a_append_only; COMMIT;` | `UPDATE 1`, puis `COMMIT`. | | |
| 7 | Dans une autre console : `make audit-verify AUDIT_ARGS="--org plateforme"` | Code de sortie **1** (make signale l'échec). Ligne `audit_chain_broken` avec `broken_seq` = **2**, `reason` = `entry_hash_mismatch`, `entries_checked` = 1. | | |
| 8 | `make audit-verify` (toutes les chaînes) | Code 1 ; seule la chaîne de `plateforme` est rompue, les autres sont `audit_chain_verified`. | | |
| 9 | Relire la fin de la chaîne (requête de l'étape 4) | Nouvelle entrée `AUDIT_CHAIN_VERIFIED` avec `details` = `{"result": "broken", "broken_seq": 2, "reason": "entry_hash_mismatch", …}` : la rupture est elle-même tracée. | | |
| 10 | `make audit-verify AUDIT_ARGS="--org inconnue"` | Code 2, ligne `audit_verify_unknown_organization`. | | |

## Remise en état

Retirer la clé ajoutée, dans la console SQL de l'étape 3 :
`BEGIN; ALTER TABLE app.audit_log DISABLE TRIGGER trg_a_append_only; SELECT set_config('app.current_org_id', (SELECT id::text FROM app.organization WHERE slug = 'plateforme'), true); UPDATE app.audit_log SET details = details - 'recette' WHERE seq = 2; ALTER TABLE app.audit_log ENABLE TRIGGER trg_a_append_only; COMMIT;`
puis `make audit-verify` : code 0 (les entrées `AUDIT_CHAIN_VERIFIED` « broken » restent, elles
sont valides dans la chaîne). À défaut : `make reset-dev` (détruit toutes les données de dev).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 03/12/2026 | `task/E2.2a-verify-chain` | — | non jouée | Démonstrations en pause ; scénario couvert par `tests/integration/core/test_audit_chain.py` |
