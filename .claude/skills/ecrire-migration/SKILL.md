---
name: ecrire-migration
description: Écrire une migration Alembic Kimoko (base kimoko_private ou kimoko_public) avec contraintes nommées, RLS, GRANT, triggers d'immutabilité, downgrade testé et tests de base associés.
---

# Écrire une migration

## 1. Préparer

1. Lire les tables concernées dans `docs/DATABASE_DESIGN.md` (§6 à §13 privée, §16 publique) et les conventions (§2).
2. Vérifier l'ordre de création par epic (§23) : ne créer que ce que l'epic courant prévoit. Les tables réservées des phases 2–4 (§19) ne se créent pas.
3. Choisir l'arbre : `-n private` ou `-n public` (§20.1). Nom de fichier `<AAAAMMJJ>_<epic-tâche>_<objet>.py`, ex. `20261205_E5_4_page_seal.py`.
4. Une migration par tâche du plan qui change le schéma.

## 2. Écrire

Partir éventuellement de `uv run alembic -n private revision --autogenerate -m "<message>"` (`CLAUDE.md` §8.2), puis **relire et compléter** :

- noms : tables au singulier `snake_case`, `id uuid` (UUIDv7), `timestamptz` UTC, contraintes `ix_`, `uq_`, `fk_`, `ck_`, `trg_` (`CLAUDE.md` §9.4, `DATABASE_DESIGN.md` §2) ;
- types énumérés conformes à §5 ;
- toute table de contenu : `organization_id uuid NOT NULL`, RLS `ENABLE` + `FORCE` + politique `tenant_isolation` par `kimoko.core.migrations.enable_tenant_rls(table)` (§4.2), et une graine dans `tests/fixtures/tenants.py`. Une table globale sans RLS doit figurer dans la liste §4.3 et dans `GLOBAL_TABLES` de la même fixture ;
- `GRANT` explicites pour `app_rw`, y compris par colonne, aucun droit à `PUBLIC` (§3.2) ; `REVOKE UPDATE, DELETE` sur les tables d'ajout seul ;
- triggers en PL/pgSQL `SECURITY INVOKER`, message = code stable (`RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '<code>'`) traduit par `core.errors` (§14) ;
- données de référence par migration (§18.1) ;
- valeurs métier modifiables en données, pas en dur (`CLAUDE.md` §9.4).

## 3. Interdits

- Tables scellées (`page`, `block`, `block_source`, `page_seal`, `page_key`, `audit_log`, `status_change`, `publication_history`, `fixity_check`) : **ajout de colonnes uniquement**, nullable ou avec défaut. Jamais de `DROP COLUMN`, de type destructeur, ni d'`UPDATE` de masse sur des lignes archivées (§20.1, `CLAUDE.md` §9.4, §14).
- Aucune migration ne modifie ni ne supprime une page, un bloc, un sceau ou une entrée de journal (`CLAUDE.md` §14).
- Migrations de données : en lot, par organisation (`SET LOCAL app.current_org_id`), car `app_owner` est soumis à la RLS (§20.1).
- Jamais de rôle `BYPASSRLS`, jamais `app_rw` propriétaire des tables (`CLAUDE.md` §9.4).

## 4. Vérifier

- `uv run alembic -n <arbre> upgrade head`, puis `downgrade -1`, puis `upgrade head`. La CI joue `upgrade head` → `downgrade base` → `upgrade head` sur les deux bases. Une exception à la réversibilité exige un commentaire dans la migration **et** un ADR (§20.1).
- Tests de base (§22) : un test par trigger d'immutabilité en SQL direct avec `app_rw` + test jumeau par l'API ; `test_rls_tenant_tables.py` (généré depuis le catalogue), `test_grants.py` à jour.

## Terminé quand

- Toute la liste de contrôle de `docs/DATABASE_DESIGN.md` §20.2 est cochée.
- `DATABASE_DESIGN.md` est mis à jour si le schéma de référence change.
- Définition de « terminé » complète : `CLAUDE.md` §13.
