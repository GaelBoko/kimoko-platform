# RCT-E12-01 — Retirer une publication

| | |
|---|---|
| Tâche | E12.1a |
| Version minimale | `main` après fusion d'E12.1a |
| Durée | ~40 min |
| Règles vérifiées | R17, H-23, API-17, INV-1, INV-3, INV-5, INV-6, INV-9, DOM-11, ADR 0083 |

## Objectif

Vérifier qu'une publication retirée par un membre autorisé disparaît de toute la zone publique (portail, recherche, bucket `public`, OAI-PMH `deleted`), que sa page archivée reste intacte, que l'historique garde le motif et que le journal n'en garde que la longueur. Vérifier aussi qu'une publication dont `expires_at` est passé expire de la même façon.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; les workers `default` et `publisher` tournent (`docker ps --filter name=kimoko-worker`).
- Ben (auteur), Awa (archiviste de la même organisation), un tiers sans rôle sur le document, et un membre d'une autre organisation.
- Un document « Mouyondzi » publié **en entier** (voir RCT-E11-04) : la page archivée porte le texte `canarie12a`. `REQ` : la demande ; `PUB` : la publication.
- Raccourcis : `PUBURL=https://portail.kimoko.localhost/public/v1` (ajouter `-k` à `curl` si besoin) ; `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.

## Données

Fictives. Motif valide : « Publication faite par erreur, à corriger avant de republier. » Motif trop court : « erreur ».

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Avant le retrait : `curl -sk "$PUBURL/search?q=canarie12a"`, `$SQL_PUB "SELECT is_active, public_page_count FROM pub.publication"`, `$SQL_PUB "SELECT is_deleted FROM pub.oai_record"`, et la page sur le portail | La page est trouvée et affichée ; publication active ; enregistrement OAI non supprimé. | | |
| 2 | Relever les clés : `$SQL_PRIV "SELECT public_object_key, deleted_at FROM app.public_representation"` et la page archivée : `$SQL_PRIV "SELECT id, state FROM app.page"` | Clés renseignées, `deleted_at` vide ; page `archived`. Garder ces valeurs. | | |
| 3 | Un tiers sans rôle sur le document : `POST /api/v1/publications/<PUB>/withdraw` (`Idempotency-Key`, `{ "reason": "Publication faite par erreur, à corriger avant de republier." }`) | `404`. Rien ne change. Même résultat pour un membre d'une autre organisation. | | |
| 4 | Ben, sans `Idempotency-Key` | `428 IDEMPOTENCY_KEY_REQUIRED`. | | |
| 5 | Ben, avec `{ "reason": "erreur" }`, puis avec un motif de 1001 caractères | `422 VALIDATION_ERROR`, champ `reason`. Aucun changement d'état. | | |
| 6 | Ben, avec le motif valide | `202`, `{ id, request_id, state: "withdrawn", ended_at }`. | | |
| 7 | Rejouer exactement le même appel (même clé) | Même réponse `202` ; aucun second retrait (une seule ligne `WITHDRAWN` à l'étape 11). | | |
| 8 | Attendre quelques secondes, puis : `$SQL_PRIV "SELECT status FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.unpublish' ORDER BY id DESC LIMIT 1"` | `succeeded`. `docker logs kimoko-worker-publisher` : ligne `publication_copy_cleared`, sans texte de page. | | |
| 9 | Zone publique : la page du portail, `curl -sk -i $PUBURL/publications/<org>/<slug>`, `curl -sk "$PUBURL/search?q=canarie12a"` | `404` pour la publication et la page ; la recherche ne trouve plus `canarie12a`. | | |
| 10 | `$SQL_PUB "SELECT is_active, public_page_count FROM pub.publication"`, `$SQL_PUB "SELECT count(*) FROM pub.page"`, `$SQL_PUB "SELECT count(*) FROM pub.block"`, `$SQL_PUB "SELECT count(*) FROM pub.search_entry"` | Publication inactive, `public_page_count` = 0 ; 0 page, 0 bloc, 0 entrée de recherche. | | |
| 11 | OAI-PMH : `curl -sk "https://portail.kimoko.localhost/oai?verb=ListRecords&metadataPrefix=oai_dc"` et `$SQL_PUB "SELECT is_deleted, metadata_dc FROM pub.oai_record"` | L'enregistrement est servi `deleted` (`status="deleted"`), sans métadonnées ; `is_deleted` vrai, `metadata_dc` nul. | | |
| 12 | Bucket `public` (client MinIO de dev) : lister les objets sous `<organization_id>/<PUB>/` | Aucun objet. | | |
| 13 | `$SQL_PRIV "SELECT public_object_key, sha256, deleted_at FROM app.public_representation"` | Les mêmes lignes qu'à l'étape 2, empreintes intactes, `deleted_at` renseigné (H-23). | | |
| 14 | `$SQL_PRIV "SELECT state, ended_at FROM app.publication"` puis `$SQL_PRIV "SELECT state FROM app.publication_request WHERE id = '<REQ>'"` | Les deux `withdrawn` ; `ended_at` renseigné, identique à la réponse de l'étape 6. | | |
| 15 | La page archivée : `$SQL_PRIV "SELECT id, state FROM app.page"` ; la page dans l'espace privé de Ben | Inchangée (`archived`, même empreinte de scellement) ; toujours lisible par Ben (INV-1). | | |
| 16 | `$SQL_PRIV "SELECT event, actor_id, details FROM app.publication_history WHERE publication_id = '<PUB>' ORDER BY occurred_at DESC LIMIT 1"` | `WITHDRAWN`, `actor_id` = Ben, `details.reason` = le motif. | | |
| 17 | `$SQL_PRIV "SELECT operation, actor_system, details FROM app.audit_log WHERE operation = 'PUBLICATION_WITHDRAWN'"` | Une ligne ; `details` : `request_id`, `document_id`, `from_state` = `published`, `to_state` = `withdrawn`, `reason_length`. **Jamais** le texte du motif. | | |
| 18 | `$SQL_PRIV "SELECT event_type, payload FROM app.outbox_event WHERE event_type = 'PublicationWithdrawn'"` | Une ligne ; `payload` : `publication_id`, `request_id`, `document_id`. | | |
| 19 | Retirer de nouveau la même publication (nouvelle `Idempotency-Key`) | `409 PUBLICATION_INVALID_TRANSITION`, `extensions.from` = `withdrawn`. | | |
| 20 | Chercher `canarie12a` et le texte du motif dans `app.audit_log`, `app.outbox_event`, `docker logs` des workers et `kimoko_public` | Aucune occurrence. Le motif n'est que dans `publication_history.details`. | | |
| 21 | Archiviste : republier le document (nouvelle demande), puis le retirer avec le compte d'Awa | `202`. Mêmes effets qu'aux étapes 8 à 14 (droit `all` de l'archiviste). | | |
| 22 | **Expiration.** Republier le document, puis : `$SQL_PRIV "UPDATE app.publication SET expires_at = now() - interval '1 day' WHERE state = 'published'"` (base de dev). Tout de suite : `curl -sk -i $PUBURL/publications/<org>/<slug>` | `404` dès maintenant : `public-api` masque la publication à `expires_at` (API-17), avant le passage de la tâche. | | |
| 23 | Différer la tâche quotidienne sans attendre 00:15 UTC : `$SQL_PRIV "SELECT procrastinate.procrastinate_defer_jobs_v2(ARRAY[ROW('publication', 'publication.expire_due', 0, NULL, NULL, '{\"timestamp\": 0}'::jsonb, NULL, NULL)::procrastinate.procrastinate_job_to_defer_v2])"`, attendre quelques secondes, puis `$SQL_PRIV "SELECT state, ended_at FROM app.publication"` | `expired`, `ended_at` renseigné ; la demande `expired`. | | |
| 24 | `$SQL_PRIV "SELECT event, actor_id FROM app.publication_history ORDER BY occurred_at DESC LIMIT 1"` puis le journal `PUBLICATION_EXPIRED` | Historique `EXPIRED` sans acteur. Journal : `actor_system = system:publication-expiry`, `details` : `request_id`, `document_id`, `from_state`, `to_state`, `expires_at`. | | |
| 25 | Après le job `publication.unpublish_expired` : `pub`, bucket `public`, OAI, `deleted_at` des `public_representation` | Mêmes constats qu'aux étapes 10 à 13. La page archivée est intacte. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. Un retrait et une expiration sont définitifs ; pour rejouer, créer une nouvelle demande de publication.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E12.1a-withdraw-expire | | non jouée | Écrite avec la tâche (démos en pause). |
