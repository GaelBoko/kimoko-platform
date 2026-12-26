# RCT-E11-04 — Publier une demande prête

| | |
|---|---|
| Tâche | E11.3b3 |
| Version minimale | `main` après fusion d'E11.3b3 |
| Durée | ~30 min |
| Règles vérifiées | INV-3, INV-6, INV-8, INV-9, INV-11, INV-12, R16, H-18, ADR 0072, ADR 0078 |

## Objectif

Vérifier que le `worker-publisher` publie une demande passée à `ready` : la copie publique est écrite dans le bucket `public` et dans `pub`, les lignes privées et le journal suivent, la demande passe à `published`. Un bloc exclu du périmètre n'apparaît nulle part côté public. Vérifier aussi qu'un slug déjà pris fait échouer le job sans rien écraser.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; les workers `default` et `publisher` tournent (`docker ps --filter name=kimoko-worker`).
- Ben (auteur) et un document « Mouyondzi » avec une page archivée de deux blocs de texte : le bloc A contient `canarie11a`, le bloc B contient `canarie11b`.
- Une demande de Ben dont le périmètre est cette page **sans le bloc B** (bloc exclu), soumise, avec licence, puis autorisée (voir RCT-E10-02). Les contrôles passent : `state = ready`.
- Raccourci SQL : `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET` de la demande, puis après quelques secondes de nouveau | `state = ready`, puis `published`. `docker logs kimoko-worker-publisher` : ligne `publication_published` avec `request_id` et `publication_id`, aucun texte de bloc. | | |
| 2 | `$SQL_PUB "SELECT id, slug, is_active, public_page_count FROM pub.publication"` | Une ligne active, `slug` = slug du document, `public_page_count` = 1. | | |
| 3 | `$SQL_PUB "SELECT number, public_identifier, is_partial, public_copy_key, public_sha256 FROM pub.page"` | Une page, numéro égal au numéro archivé, `public_identifier` de la forme `{org_slug}/{doc_slug}/p/{numéro}`, `is_partial` vrai (un bloc exclu), clé de copie renseignée. | | |
| 4 | `$SQL_PUB "SELECT position, type, text_html, is_unsourced FROM pub.block ORDER BY position"` | Un seul bloc : celui qui contient `canarie11a`. `is_unsourced` calculé (vrai si le bloc n'a aucune source, INV-8). Aucune trace de `canarie11b`. | | |
| 5 | `$SQL_PUB "SELECT public_text FROM pub.search_entry"` | Une ligne, avec `canarie11a` ; **aucun** `canarie11b` (INV-9, INV-12 pour un bloc `sacred`). | | |
| 6 | Dans le bucket `public` (nom : `KIMOKO_STORAGE_BUCKET_PUBLIC`), lister les objets sous les clés de l'étape 3, puis chercher `canarie11b` dans leurs octets (PDF, texte) | Chaque clé de `pub.page` existe ; `canarie11b` est absent de tous les objets. | | |
| 7 | `$SQL_PRIV "SELECT id, state, public_slug, published_at FROM app.publication"` | Une ligne `published`, même `id` que `pub.publication`. | | |
| 8 | `$SQL_PRIV "SELECT state FROM app.publication_request WHERE id = '<id de la demande>'"` | `published`. | | |
| 9 | `$SQL_PRIV "SELECT kind, public_object_key FROM app.public_representation"` | Les clés correspondent à des objets du bucket de l'étape 6. | | |
| 10 | `$SQL_PRIV "SELECT event, actor_id, details FROM app.publication_history ORDER BY occurred_at"` | Une entrée `PUBLISHED` sans acteur humain ; `details` ne contient que des compteurs. | | |
| 11 | Journal d'audit : `$SQL_PRIV "SELECT operation, actor_system, object_type, details FROM app.audit_log WHERE operation = 'PUBLICATION_PUBLISHED'"` | Une ligne, `actor_system = system:publisher`, objet `publication` ; `details` : `request_id`, `run_id`, `pages` = 1, `partial_pages` = 1, `files`. Aucune trace de `canarie11a` ni de `canarie11b`. | | |
| 12 | `$SQL_PRIV "SELECT event_type, payload FROM app.outbox_event WHERE event_type = 'PublicationPublished'"` | Une ligne dont le `payload` contient `publication_id`, `request_id` et `document_id` seulement. | | |
| 13 | Rejouer le job (le remettre en `todo` dans `procrastinate.procrastinate_jobs`, base de dev) ou relancer l'événement | Rien ne change : la demande n'étant plus `ready`, le worker note `publication_skipped` ; toujours une seule publication, une seule ligne de journal. | | |
| 14 | Slug déjà pris : créer une seconde demande de Ben sur un autre document de même slug public dans la même organisation (ou le même document, une seconde demande de la même page), la mener à `ready` | Le job échoue sur `slug_taken` : `$SQL_PRIV "SELECT status, attempts FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.generate_public_copy'"` montre `todo` (nouvel essai) ou `failed`. La demande reste `ready`. | | |
| 15 | Après l'étape 14, relire `pub.publication`, `pub.block`, `pub.search_entry` | Inchangés : une seule publication, le contenu de la première intact, aucune ligne de la seconde (rien n'est écrit avant le refus). | | |
| 16 | Après l'étape 14, `$SQL_PRIV "SELECT count(*) FROM app.publication"` et le journal | Toujours 1 publication ; aucun second `PUBLICATION_PUBLISHED`. | | |
| 17 | Page archivée pendant la campagne (E11.7a, ADR 0078) : sur une demande au périmètre `document`, arrêter `kimoko-worker-default`, autoriser, archiver une nouvelle page, relancer le worker | La demande est publiée **sans** cette page (absente de `app.publication_page` et de `pub.page`, INV-11) ; elle reçoit ensuite sa propre campagne (voir RCT-E11-10, étapes 12 et 13). | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. À défaut, supprimer le job de l'étape 14 : `DELETE FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.generate_public_copy' AND status IN ('todo','failed')`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 24/12/2026 | task/E11.3b3-publish-service | | non jouée | Écrite avec la tâche (démos en pause). |
| 26/12/2026 | task/E11.7a-future-page-checks | | non jouée | Étape 17 ajoutée : page archivée pendant la campagne écartée. |
