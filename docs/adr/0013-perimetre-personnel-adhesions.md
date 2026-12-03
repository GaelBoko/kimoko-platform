# 0013 — Périmètre personnel : lire ses propres adhésions sans organisation active

- Statut : accepté (par Gael le 03/12/2026)
- Date : 01/12/2026
- Tâche : E1.2a
- Règles concernées : INV-4, INV-5, DB-02, DB-04, DB-25, **H-25** (nouvelle hypothèse)

## Contexte

Depuis E1.1, `membership` et `membership_role` sont sous RLS `tenant_isolation` (`organization_id = app.current_org()`). Une transaction ne voit donc que les adhésions de l'organisation active.

Or trois besoins de la phase 1 se placent **avant** le choix d'une organisation :

- l'authentification (E1.2) cherche l'utilisateur par `keycloak_sub` alors que ni son identifiant ni son organisation ne sont connus ;
- `GET /me` (E1.5) liste les organisations dont l'utilisateur est membre, avec ses rôles ;
- le choix de l'organisation active (E1.6) propose ces mêmes organisations.

Le `DbScope` d'E0.3 n'admettait que deux contextes : une organisation, ou la plateforme (DB-04). Aucun ne permet de lire les adhésions d'un utilisateur dans plusieurs organisations. Le pack ne tranche pas ce point : c'est une ambiguïté nouvelle (`CLAUDE.md` §4).

## Décision

🟡 **HYPOTHÈSE H-25** — Un troisième contexte de transaction, le **périmètre personnel**, existe à côté du contexte d'organisation et du contexte de plateforme :

1. `DbScope.for_user(user_id)` : ni `app.current_org_id`, ni `app.platform_scope` ; `app.user_scope = 'on'` et `app.current_user_id` = l'utilisateur. Il est exclusif des deux autres (contrôlé par `DbScope`).
2. Dans ce contexte, une politique RLS **en lecture seule** `own_membership` rend visibles, sur `membership` et `membership_role`, les seules lignes de l'utilisateur courant :
   ```sql
   CREATE POLICY own_membership ON app.membership FOR SELECT
     USING (app.current_org() IS NULL
            AND current_setting('app.user_scope', true) = 'on'
            AND app.current_app_user() IS NOT NULL
            AND user_id = app.current_app_user());
   -- membership_role : même condition, par EXISTS sur app.membership.
   ```
3. `DbScope.for_user(None)` (drapeau posé, aucun utilisateur) ne voit que les tables globales (`organization`, `app_user`, `role`, `platform_role`) : c'est le contexte de la recherche par `keycloak_sub`.
4. Aucune écriture n'est possible dans le périmètre personnel : les politiques d'écriture restent `tenant_isolation`. Le provisionnement juste à temps écrit l'adhésion `visitor` dans une transaction dont `app.current_org_id` = organisation principale (`DATABASE_DESIGN.md` §6).
5. Le périmètre personnel ne remplace pas `TenantContext` : toute lecture de contenu se fait dans une organisation active, vérifiée contre les adhésions actives (E1.3).

Isolation : la politique est un objet de migration (`20261201_E1_2_own_membership`), réversible ; le contexte est une méthode de `DbScope`. Changer d'avis revient à supprimer la politique et la méthode.

## Options écartées

- **Fonction `SECURITY DEFINER` renvoyant les adhésions** : interdite hors fonctions de supervision (DB-25), et contournerait la RLS.
- **Politique `user_id = current_app_user()` sans condition de contexte** : dans une transaction de l'organisation A, la liste des membres de A contiendrait aussi l'adhésion de l'utilisateur à B. Fuite entre organisations dans une liste, contraire à INV-5 et à l'esprit de DB-02.
- **Condition « aucune organisation fixée » sans drapeau explicite** : un contexte oublié (utilisateur fixé, organisation absente par erreur) rendrait des lignes visibles. Le drapeau `app.user_scope` impose un choix explicite, comme `app.platform_scope` (DB-04).
- **Boucler sur toutes les organisations** avec une transaction par organisation : coûteux, et révèle à l'application l'existence d'organisations sans lien avec l'utilisateur.
- **Lire les adhésions dans le jeton** : interdit, les rôles sont lus en base (`SECURITY_MODEL.md` §4.3).

## Conséquences

- Code : `kimoko.core.db.DbScope.for_user`, variable `app.user_scope` posée par `UnitOfWork` (locale à la transaction).
- Données : aucune donnée nouvelle ; deux politiques RLS en lecture seule.
- Ce qui est visible en plus : pour l'utilisateur courant seulement, l'identifiant des organisations dont il est membre et ses rôles. Ce sont ses propres données ; l'annuaire `organization` est déjà une table globale (`DATABASE_DESIGN.md` §4.3).
- Tests : `tests/security/test_rls_user_scope.py` (propres adhésions visibles dans toutes les organisations, jamais celles d'autrui, rien sans drapeau ou sans utilisateur, rien de plus dans un contexte d'organisation, aucune écriture), `tests/integration/core/test_unit_of_work.py`.
- Le test généralisé d'E1.4 (« sans organisation fixée, aucune ligne ») porte sur le contexte sans drapeau ; il doit exclure le périmètre personnel de `membership` et `membership_role`, et lui seul.
- Réversibilité : `downgrade` supprime les deux politiques ; aucune donnée à migrer.
