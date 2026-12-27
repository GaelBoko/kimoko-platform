# 0085 — Lecture et modification d'une publication

- Statut : proposé
- Date : 27/12/2026
- Tâche : E12.1c
- Règles concernées : INV-4, INV-5, INV-9, R17, H-03, H-21, API-03 ; ADR 0079, 0083, 0084

## Contexte

Après le retrait, l'expiration (ADR 0083), la suspension et la reprise (ADR 0084), il reste à lire les publications et à en modifier les options. Le pack liste `GET /publications`, `GET /publications/{id}`, `GET /publications/{id}/history` et `PATCH /publications/{id}` (`API_SPECIFICATION.md` §8.9) sans contrat détaillé ni règle de modification. E12.1c est découpée : **E12.1c1** livre la lecture ; **E12.1c2** livre le `PATCH` avec sa migration.

Points ouverts : quels documents l'appelant peut-il voir ; comment calculer l'`ETag` alors que `app.publication` n'a pas de colonne `updated_at` (API-03 le dérive de `(id, updated_at)`) ; qui voit le motif d'un retrait ou d'une suspension, stocké dans `publication_history.details.reason`.

## Décision

### Livré en E12.1c1 (lecture)

1. **`GET /api/v1/publications?document_id=&state=&cursor=&limit=`.** Liste paginée par curseur (`items`, `next_cursor`), triée par `published_at` puis `id` décroissants. Chaque élément (`PublicationSummaryOut`) : `id`, `request_id`, `document_id`, `state`, `public_title`, `public_slug`, `published_at`, `ended_at`, `expires_at`, `public_url`. Le filtre est appliqué **dans la requête SQL**, avant tri et pagination (INV-4), par `readable_document_ids` du module `documents` : permission `search.private`, dont la ligne de la matrice est identique à `document.read` (H-21). Un `state` inconnu donne `422 VALIDATION_ERROR` ; sans organisation active, `ORGANIZATION_REQUIRED`. Une autre organisation obtient une liste vide (INV-5, RLS). Le filtre de droits exige le second facteur pour l'archiviste et l'`org_admin` : `403 MFA_REQUIRED` sans lui, comme pour les autres routes.
2. **`GET /api/v1/publications/{id}`.** Détail (`PublicationOut`) : le résumé ci-dessus plus `license`, `download_terms`, `include_future_pages` (lus sur la demande), `pages` (`PublicationPageOut` : `page_id`, `number`, `is_full_page`, `published_at`, `withdrawn_at` ; toutes les pages, retirées comprises, sans pagination) et `can` (`PublicationCan` : `update`, `withdraw`, `suspend`, `resume`), calculé avec les mêmes politiques que les actions, sans les exécuter ni tenir compte du second facteur (affichage, API-04). `public_url` = `{KIMOKO_PUBLIC_URL}/p/{org_slug}/{public_slug}`, **seulement si l'état est `published`** (`null` sinon, ou si l'URL du portail n'est pas configurée). `can.update` suit déjà la règle d'E12.1c2 (`publication.authorize` et état `published` ou `suspended`), mais le `PATCH` n'existe qu'en E12.1c2. `404` si le document n'est pas lisible, si la publication est d'une autre organisation ou sans organisation active.
3. **`ETag`.** En-tête `ETag` du détail = empreinte de l'id de la publication et de `publication_request.updated_at`. La demande est modifiée à chaque changement d'état ou d'option ; elle porte donc la date que `app.publication` n'a pas.
4. **`GET /api/v1/publications/{id}/history?cursor=&limit=`.** `PublicationHistoryOut` (`items`, `next_cursor`), paginé par curseur, dans l'ordre chronologique (`occurred_at`, `id`, R17), limité aux lignes dont `publication_id` est celui de la publication. Chaque entrée (`PublicationHistoryEntryOut`) : `id`, `event`, `actor_id`, `occurred_at`, `details`. La clé `details.reason` (motif d'un retrait ou d'une suspension) est retirée sans `publication.authorize` sur le document ; ces lecteurs voient l'évènement (type, date, acteur) sans le motif.
5. Aucune migration, aucun changement de la zone publique, aucune opération d'audit (lecture).

### À venir en E12.1c2 (non réalisé en E12.1c1)

6. **`PATCH /publications/{id}`.** `expires_at` futur ou `null` (`422` sinon) ; `download_terms` ; accepté en `published` et `suspended`, `409 PUBLICATION_INVALID_TRANSITION` en `withdrawn` et `expired`. `If-Match` avec l'`ETag` ci-dessus.
7. **Cohérence.** Demande et publication sont modifiées ensemble ; sinon `kimoko publisher rebuild` et la reprise refusent l'écart.
8. **Traces.** Nouvel évènement d'historique `UPDATED` et nouvelle opération d'audit `PUBLICATION_UPDATED` (le pack n'en prévoit pas ; ajout au catalogue).
9. **Zone publique.** Le publisher met à jour la seule ligne publique et vide le cache.
10. **Migration.** `GRANT UPDATE (expires_at, download_terms) ON app.publication` à `app_rw`.

## Options écartées

- **Colonne `updated_at` sur `app.publication` pour l'ETag** : migration et trigger sur une table que seul le cycle de vie modifie ; la demande porte déjà la date, modifiée dans la même transaction.
- **Nouvelle fonction de lecture dans `documents`** : `readable_document_ids` exprime déjà la règle (H-21) ; la dupliquer ferait diverger la liste des publications et la recherche (INV-4).
- **Motif visible de tous les lecteurs** : le motif peut citer des personnes ou des circonstances (modération, retrait) ; il reste réservé à ceux qui peuvent autoriser la publication du document.

## Conséquences (code, données, migration, réversibilité)

- Code : trois routes en lecture et leurs services dans `modules/publication`, appel de `documents.api` (`readable_document_ids`), politiques `can`.
- Données : aucune migration en E12.1c1 ; la migration `GRANT UPDATE` vient avec E12.1c2.
- Réversible : lecture seule.
- Divergences du pack à aligner : (a) aucun contrat détaillé pour ces endpoints ni règle de `PATCH` : précisés dans `API_SPECIFICATION.md` §8.9 ; (b) API-03 parle de `(id, updated_at)` : pour une publication, `updated_at` est celui de la demande ; (c) `GET /publications/{id}/history` est listé sous `document.read` : le motif exige en plus `publication.authorize`.
