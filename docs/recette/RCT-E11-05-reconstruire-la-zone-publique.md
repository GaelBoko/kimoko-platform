# RCT-E11-05 — Reconstruire la zone publique

| | |
|---|---|
| Tâche | E11.3c |
| Version minimale | `main` après fusion d'E11.3c |
| Durée | ~30 min |
| Règles vérifiées | INV-3, INV-5, INV-6, H-23, DEP-09, ADR 0003, ADR 0073 |

## Objectif

Vérifier que `kimoko publisher rebuild --org <slug>` refait la zone publique d'une organisation depuis la zone privée : état public identique (hors identifiants des blocs `pub`), objet orphelin du bucket supprimé, publication suspendue absente, journal `PUBLIC_ZONE_REBUILT`, codes de sortie 0, 1 et 2.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; le conteneur `worker-publisher` tourne.
- Une publication `published` (voir RCT-E11-04) pour l'organisation de slug `<slug>`, avec le bloc `canarie11a`.
- Raccourcis : `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.
- Noter l'état de départ : `$SQL_PUB "SELECT id, slug, is_active, public_page_count FROM pub.publication"` et `$SQL_PUB "SELECT number, public_copy_key, public_sha256 FROM pub.page ORDER BY number"`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `docker compose exec worker-publisher kimoko publisher rebuild --org <slug>` ; `echo $?` | Code de sortie 0. Journal technique `public_zone_rebuilt` avec des compteurs, aucun texte de bloc. | | |
| 2 | Relire les deux requêtes de l'état de départ | Identiques : mêmes `id`, `slug`, `is_active`, `public_page_count`, mêmes clés et empreintes de page. | | |
| 3 | `$SQL_PUB "SELECT text_html FROM pub.block"` | Le bloc `canarie11a` est présent (identifiants de blocs différents : attendu, ADR 0071). Aucun texte exclu du périmètre. | | |
| 4 | Journal : `$SQL_PRIV "SELECT operation, actor_system, object_type, details FROM app.audit_log WHERE operation = 'PUBLIC_ZONE_REBUILT'"` | Une ligne, `actor_system = system:publisher`, `object_type = organization`, `details` : `rebuilt` = 1, `withdrawn` = 0, `refused` = 0, `deleted_objects` = 0. Aucun contenu. | | |
| 5 | `$SQL_PRIV "SELECT count(*) FROM app.publication_history"` avant et après l'étape 1 | Inchangé : pas de ligne d'historique pour la reconstruction. | | |
| 6 | Déposer un objet orphelin dans le bucket `public` sous `<organization_id>/orphan.txt` (client MinIO de dev), puis relancer la commande | Code 0 ; l'objet est supprimé ; les clés de `pub.page` existent encore ; `details.deleted_objects` = 1 dans la nouvelle ligne de journal. | | |
| 7 | Déposer un objet sous le préfixe d'une autre organisation, puis relancer | Cet objet reste en place (aucune autre organisation n'est touchée, INV-5). | | |
| 8 | Suspendre la publication (écran de modération ou API), puis relancer la commande | Code 0 ; `pub.publication.is_active = false`, `public_page_count = 0` ; le portail ne la sert plus ; `details.withdrawn` = 1 ; la ligne privée reste `suspended`. | | |
| 9 | Slug inconnu : `kimoko publisher rebuild --org inconnu` ; `echo $?` | Code 2 avec un message clair. | | |
| 10 | Cas `mismatch` (base de dev seulement) : avec le rôle propriétaire, modifier `app.publication_page.public_sha256` d'une publication `published` (après l'avoir remise en `published`), puis relancer | Code 1 ; la publication est rapportée `mismatch` ; son état `pub` et ses objets n'ont pas changé ; `details.refused` = 1. | | |
| 11 | Pendant une reconstruction longue, faire passer une autre demande à `ready` | Le job de publication attend le verrou, puis s'exécute une fois la reconstruction finie ; aucune de ses clés n'est supprimée par le ménage. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. À défaut, remettre la valeur d'origine de `public_sha256` (étape 10) et supprimer les objets déposés dans le bucket (étapes 6 et 7).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 25/12/2026 | task/E11.3c-publisher-rebuild | | non jouée | Écrite avec la tâche (démos en pause). |
