# 0094 — Supervision de plateforme sans contenu : deux fonctions `SECURITY DEFINER`

- Statut : proposé
- Date : 29/12/2026
- Tâche : E13.5b
- Règles concernées : INV-4, INV-5, INV-9, INV-11, SEC-01, DB-04, DB-25 ; ADR 0082

## Contexte

`DATABASE_DESIGN.md` §15.3 prévoit `app.platform_anomalies(since)` et `app.platform_pilot_metrics()`, seuls objets `SECURITY DEFINER` autorisés (DB-25), pour `GET /platform/anomalies` et `GET /platform/metrics` (`API_SPECIFICATION.md` §8.12). Le contexte de plateforme ne voit aucune table de contenu (`app.current_org()` y vaut NULL, DB-04) et le propriétaire `app_owner` est lui aussi soumis à la RLS forcée : une fonction `SECURITY DEFINER` ne contourne donc rien par elle-même.

## Décision

1. **Parcours par organisation, sous la RLS existante.** Chaque fonction (plpgsql, propriétaire `app_owner`, `SET search_path = pg_catalog, pg_temp`) refuse de s'exécuter si `app.platform_scope <> 'on'` (`42501 PLATFORM_SCOPE_REQUIRED`). Pour chaque organisation, elle quitte la portée de plateforme, fixe `app.current_org_id`, compte sous les politiques `tenant_isolation` existantes, puis rend `platform_scope = 'on'` et `current_org_id = ''` avant de rendre la main. Aucune nouvelle politique, aucun `BYPASSRLS`. Une erreur en cours de boucle interrompt l'instruction, donc la transaction (ou revient au point de sauvegarde de l'appelant, qui restaure les réglages).
2. **Colonnes.** `organization_id` et des entiers seulement : `checks_failed`, `checks_uncertain` (résultats de contrôle des exécutions commencées depuis `since`), `reports_open` (signalements non traités), `fixity_failures` (contrôles d'intégrité en échec depuis `since`) ; `archived_pages`, `active_members` (adhésions non révoquées de comptes non désactivés). Jamais d'identifiant de document, de page, de bloc ou de fichier, jamais de texte.
3. **Droits SQL.** `REVOKE ALL … FROM PUBLIC`, `GRANT EXECUTE` à `app_rw` seul. Le test DB-25 de `test_migrations.py` devient la liste **exacte** des fonctions `SECURITY DEFINER` de la base, avec propriétaire, `search_path`, aucune ACL `PUBLIC` et `EXECUTE` pour `app_rw` seul : c'est un resserrement du contrôle précédent (zéro fonction).
4. **Droits applicatifs.** `GET /platform/anomalies` : `audit.read`, grant `aggregate`, donc `central_supervisor` seul ; `GET /platform/metrics` : `platform.metrics.read`, les deux rôles de plateforme. Second facteur exigé (SEC-01). La règle `PlatformAggregatesRule` (module `admin`) n'accorde `aggregate` que sur la ressource `PLATFORM_AGGREGATES` en contexte de plateforme ; pour tout le reste, elle reprend la décision par défaut (`all` seul accorde).
5. **Fenêtre.** `since` : 30 jours par défaut ; avec fuseau, pas dans le futur, au plus un an en arrière, sinon `422 VALIDATION_ERROR` (champ `since`).
6. **Nom, slug, canari.** Le service ajoute le nom et le slug depuis la table globale `organization`, lue après la fonction. L'organisation canari (ADR 0082) est comptée comme les autres et marquée `is_canary` : son auteur a le sujet synthétique `canary:<slug>`.
7. **Journal.** Aucune entrée : c'est une lecture (SECURITY_MODEL.md §11) ; les journaux techniques ne portent aucun nombre ni identifiant de contenu.

## Options écartées

- **Politique RLS « plateforme » sur les tables de contenu** : ouvrirait une lecture de lignes au contexte de plateforme, contraire à INV-5.
- **Rôle `BYPASSRLS` ou fonction appartenant à un superutilisateur** : interdit (`CLAUDE.md` §14).
- **Vues matérialisées d'agrégats** : rafraîchissement à planifier et fraîcheur incertaine, pour un usage occasionnel.
- **Compter dans le service, une transaction par organisation** : possible, mais le service tiendrait la liste des tables de contenu et changerait de portée lui-même ; la fonction garde ce parcours en un seul endroit, contrôlé par DB-25.

## Conséquences

- Migration `e13_5b_private_platform_superv`, réversible (`DROP FUNCTION`).
- Toute nouvelle fonction `SECURITY DEFINER` fait échouer le test DB-25 tant qu'elle n'est pas ajoutée à la liste par un ADR (E13.5c prévoit les fonctions de localisation, ADR 0095).
- Coût linéaire dans le nombre d'organisations : acceptable pour le pilote.
