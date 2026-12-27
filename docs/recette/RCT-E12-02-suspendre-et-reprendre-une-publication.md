# RCT-E12-02 — Suspendre et reprendre une publication

| | |
|---|---|
| Tâche | E12.1b |
| Version minimale | `main` après fusion d'E12.1b |
| Durée | ~45 min |
| Règles vérifiées | R17, H-03, H-23, API-17, INV-1, INV-3, INV-5, INV-6, INV-9, DOM-11, ADR 0073, 0084 |

## Objectif

Vérifier qu'un `org_admin` peut suspendre une publication (disparition de toute la zone publique, portail `404`, OAI-PMH `deleted`), que l'auteur ne le peut pas (`404`), que la reprise refait la même copie publique, et qu'une page archivée pendant la suspension est publiée après la reprise.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; les workers `default` et `publisher` tournent (`docker ps --filter name=kimoko-worker`).
- Ben (auteur), Chloé (`org_admin` de la même organisation), un membre d'une autre organisation.
- Un document « Mouyondzi » publié **en entier** avec pages futures automatiques (voir RCT-E11-04) : la page 1 archivée porte le texte `canarie12b`. `PUB` : la publication ; `REQ` : la demande.
- Raccourcis : `PUBURL=https://portail.kimoko.localhost/public/v1` (`curl -k` si besoin) ; `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.

## Données

Fictives. Motif valide : « Signalement à vérifier avant de poursuivre la diffusion. » Motif trop court : « trop ».

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Avant : `curl -sk "$PUBURL/search?q=canarie12b"`, la page sur le portail, `$SQL_PUB "SELECT is_active, public_page_count FROM pub.publication"`, `$SQL_PUB "SELECT count(*) FROM pub.page"`. Noter le `sha256` public : `$SQL_PRIV "SELECT public_object_key, sha256, deleted_at FROM app.public_representation"` | Page trouvée et affichée ; publication active. Garder les valeurs. | | |
| 2 | Ben (auteur) : `POST /api/v1/publications/<PUB>/suspend` (`Idempotency-Key`, `{ "reason": "Signalement à vérifier avant de poursuivre la diffusion." }`) | `404` (seul l'`org_admin` suspend). Même résultat pour un membre d'une autre organisation. Rien ne change. | | |
| 3 | Chloé, sans `Idempotency-Key` | `428 IDEMPOTENCY_KEY_REQUIRED`. | | |
| 4 | Chloé, avec `{ "reason": "trop" }` | `422 VALIDATION_ERROR`, champ `reason`. | | |
| 5 | Chloé, avec le motif valide | `202`, `{ id, request_id, state: "suspended", ended_at: null }`. | | |
| 6 | Rejouer le même appel (même clé) | Même réponse `202` ; une seule ligne `SUSPENDED` à l'étape 11. | | |
| 7 | Attendre, puis : `$SQL_PRIV "SELECT status FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.unpublish_suspended' ORDER BY id DESC LIMIT 1"` | `succeeded`. Aucun texte de page dans `docker logs kimoko-worker-publisher`. | | |
| 8 | Portail : la page, `curl -sk -i $PUBURL/publications/<org>/<slug>`, `curl -sk "$PUBURL/search?q=canarie12b"` | `404` partout, sans mention de modération (API-17) ; la recherche ne trouve rien. | | |
| 9 | `$SQL_PUB "SELECT count(*) FROM pub.page"`, `pub.block`, `pub.search_entry`, puis le bucket `public` sous `<organization_id>/<PUB>/` | 0 ligne, 0 objet. | | |
| 10 | OAI-PMH : `curl -sk "https://portail.kimoko.localhost/oai?verb=ListRecords&metadataPrefix=oai_dc"` | L'enregistrement est servi `deleted`, sans métadonnées. | | |
| 11 | `$SQL_PRIV "SELECT state, ended_at FROM app.publication"`, la demande `$SQL_PRIV "SELECT state FROM app.publication_request WHERE id = '<REQ>'"`, `$SQL_PRIV "SELECT event, actor_id, details FROM app.publication_history WHERE publication_id = '<PUB>' ORDER BY occurred_at DESC LIMIT 1"` | Les deux `suspended`, `ended_at` nul ; historique `SUSPENDED`, acteur Chloé, `details.reason` = le motif. | | |
| 12 | `$SQL_PRIV "SELECT public_object_key, sha256, deleted_at FROM app.public_representation"` | Mêmes lignes qu'à l'étape 1, `deleted_at` **vide** (état non terminal). | | |
| 13 | Journal et outbox : `$SQL_PRIV "SELECT operation, details FROM app.audit_log WHERE operation = 'PUBLICATION_SUSPENDED'"` et `... outbox_event WHERE event_type = 'PublicationSuspended'` | Journal : `request_id`, `document_id`, `from_state`, `to_state`, `reason_length` ; **jamais** le texte. Un évènement. | | |
| 14 | Chloé, suspendre de nouveau (nouvelle clé) | `409 PUBLICATION_INVALID_TRANSITION`, `extensions.from` = `suspended`. | | |
| 15 | Pendant la suspension, Ben archive la page 2 du document | Page archivée ; aucune publication ne la reprend (publication non `published`). `$SQL_PUB "SELECT count(*) FROM pub.page"` reste 0. | | |
| 16 | Ben tente `POST /publications/<PUB>/resume` | `404`. | | |
| 17 | Chloé, sans corps, sans clé, puis avec clé | `428`, puis `202`, `{ id, request_id, state: "published", ended_at: null }`. | | |
| 18 | Attendre, puis : jobs `publication.republish` et `publication.on_publication_resumed` | Les deux `succeeded`. | | |
| 19 | Portail : la page 1, la recherche `canarie12b`, `$SQL_PUB "SELECT is_active, public_page_count FROM pub.publication"` | Page 1 de nouveau affichée à l'identique (même texte, même citation) ; recherche et OAI-PMH (non supprimé) rétablis. | | |
| 20 | `$SQL_PRIV "SELECT public_object_key, sha256 FROM app.public_representation"` et les objets du bucket `public` | Mêmes clés et mêmes empreintes qu'à l'étape 1 ; objets présents. | | |
| 21 | **Page archivée pendant la suspension.** Après quelques secondes, le portail et `$SQL_PUB "SELECT count(*) FROM pub.page"` | La page 2 est publiée après la reprise (campagne puis `PublicationPageReady`, H-03) ; 2 pages publiques. | | |
| 22 | Historique et journal : dernière ligne `RESUMED` ; `PUBLICATION_RESUMED` dans `app.audit_log` ; évènement `PublicationResumed` | Présents, sans motif (DOM-11). | | |
| 23 | Resume de nouveau (nouvelle clé) | `409 PUBLICATION_INVALID_TRANSITION`, `extensions.from` = `published`. | | |
| 24 | La page 1 archivée : `$SQL_PRIV "SELECT id, state FROM app.page"` | Inchangée (`archived`, même empreinte de scellement) (INV-1). | | |
| 25 | Chercher `canarie12b` et le texte du motif dans `app.audit_log`, `app.outbox_event`, `docker logs` des workers et `kimoko_public` | Aucune occurrence (le motif n'est que dans `publication_history.details`). | | |
| 26 | **Suspension depuis `suspended`→retrait.** Suspendre à nouveau, puis retirer avec Ben (`withdraw`) | `202` ; l'état passe à `withdrawn` avec `ended_at` et `deleted_at` des fichiers privés renseigné (voir RCT-E12-01). | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 27/12/2026 | task/E12.1b-suspend-resume | | non jouée | Écrite avec la tâche (démos en pause). |
