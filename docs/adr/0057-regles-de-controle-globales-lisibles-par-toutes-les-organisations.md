# 0057 — Règles de contrôle globales : lignes sans organisation lisibles par toutes les organisations

- Statut : proposé
- Date : 21/12/2026
- Tâche : E10.1
- Règles concernées : INV-5, INV-11, DB-04, DB-16, DB-27, API-12 ; DATABASE_DESIGN.md §4.4

## Contexte

`publication_policy` porte les règles de contrôle d'une publication. DATABASE_DESIGN §12 et §4.4 prévoient des **règles globales** (`organization_id IS NULL`, créées par la migration) lisibles par toutes les organisations, et des règles propres à une organisation, avec deux politiques RLS (`policy_read`, `policy_write`) à la place de `tenant_isolation`. Or les tests de sécurité générés depuis le catalogue (`tests/security/test_rls_tenant_tables.py`) et `tests/invariants/test_inv_05_tenant_isolation.py` exigent, pour toute table portant `organization_id`, la politique `tenant_isolation` exacte et l'absence de toute ligne sans organisation visible : ils échouent sur cette table, par construction.

## Décision

1. **On suit la documentation** : `publication_policy` a `policy_read` (`organization_id IS NULL OR organization_id = app.current_org()`) et `policy_write` (`organization_id = app.current_org()`), sans `tenant_isolation`. `app_rw` ne peut écrire aucune règle globale (la `WITH CHECK` l'interdit) ; les règles ne se modifient pas (nouvelle version, aucun `UPDATE`) et ne se suppriment pas.
2. **Les tests sont étendus, pas affaiblis.** `tests/fixtures/tenants.py` déclare `GLOBAL_ROW_POLICIES` (nom et expression exacte de chaque politique). Pour cette seule table : la forme des deux politiques est vérifiée à l'identique ; les lignes **sans organisation** sont admises dans ce qu'une organisation voit (14 règles de référence, aucun contenu) ; toute ligne **d'une organisation** reste soumise aux mêmes contrôles qu'avant (A ne voit rien de B, rien sans organisation, rien en contexte de plateforme, rien en portée personnelle). Dans `test_inv_05`, le contexte de plateforme compte les lignes qui appartiennent à une organisation (`organization_id IS NOT NULL`) : il reste à zéro.
3. **Aucune donnée d'organisation n'est dans une ligne globale** : code, version, gravité, nom français, paramètres par défaut. Un résultat de contrôle (`publication_check_result`) garde sa RLS ordinaire.

## Options écartées

- **Copier les 14 règles dans chaque organisation** à sa création : garde `tenant_isolation` partout, mais contredit DB-16 et API-12 (une règle globale est unique, une organisation la paramètre sans la désactiver), et oblige à migrer chaque organisation à chaque nouvelle version d'une règle.
- **Une table séparée `publication_policy_global` sans `organization_id`** : sort de la table des tests, mais s'écarte du DDL de référence et complique la vue `v_publication_run_ready` (jointure sur deux tables).

## Conséquences (code, données, migration, réversibilité)

Migration `e10_1_private_publication` (seed des 14 règles de la phase 1, identifiants fixes). Deux fichiers de test étendus (`test_rls_tenant_tables.py`, `test_inv_05_tenant_isolation.py`) et le nettoyage des fixtures (`_clean` conserve les règles globales). Toute future table à lignes globales devra être déclarée dans `GLOBAL_ROW_POLICIES` et justifiée par un ADR. Réversible : le `downgrade` supprime la table et ses règles.
