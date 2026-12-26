# RCT-E11-11 — Contrôler une page future d'une publication « document entier »

| | |
|---|---|
| Tâche | E11.7a |
| Version minimale | `main` après fusion d'E11.7a |
| Durée | ~40 min |
| Règles vérifiées | R15, H-03, H-31, INV-3, INV-6, INV-9, INV-11, ADR 0079 |

## Objectif

Vérifier qu'une page archivée après la publication d'un document entier reçoit sa propre campagne de contrôles, limitée à elle seule :

- **tout `passed`** : l'événement `PublicationPageReady` est émis. La page n'est pas encore en ligne : le publisher l'ajoutera en E11.7b ;
- **sinon** : la page n'est pas publiée, la demande reste `published`, l'historique reçoit `CHECK_FAILED` et l'auteur est notifié.

Vérifier aussi :

- qu'une page archivée pendant la campagne de la demande est écartée de la publication (faille INV-11 corrigée), puis rattrapée ;
- que le réglage de l'organisation, `include_future_pages` et un périmètre restreint coupent le mécanisme.

## Prérequis

- `make dev`, `make migrate` et `make seed`. Les workers `default` et `publisher` tournent (`docker ps --filter name=kimoko-worker`).
- Ben (auteur) et un document « Mouyondzi » publié **en entier** : demande au périmètre `document`, `include_future_pages = true`, menée à `published` comme dans RCT-E11-04. Le document a deux pages archivées et n'est pas scellé.
- Raccourcis SQL : `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.
- `REQ` : l'identifiant de la demande. `PUB` : celui de la publication privée (`SELECT id FROM app.publication WHERE request_id = '<REQ>'`).

## Données

Fictives :
- page 3 : un bloc de texte `canarie11f` ;
- page 4 : un bloc de texte qui contient `ben.canarie11g@example.org` (donnée personnelle) ;
- page 5 : un bloc de texte `canarie11h`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben ajoute puis archive la page 3 | Le job `publication.on_page_archived` est `succeeded` : `$SQL_PRIV "SELECT status FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.on_page_archived' ORDER BY id DESC LIMIT 1"`. | | |
| 2 | `$SQL_PRIV "SELECT page_id, overall_outcome FROM app.publication_check_run WHERE request_id = '<REQ>' AND page_id IS NOT NULL"` | Une campagne pour la page 3, `passed`. | | |
| 3 | `$SQL_PRIV "SELECT event_type, payload FROM app.outbox_event WHERE event_type = 'PublicationPageReady' ORDER BY occurred_at DESC LIMIT 1"` | `request_id` = `REQ`, `publication_id` = `PUB`, `page_id` = page 3, `run_id` de l'étape 2 ; aucun contenu. | | |
| 4 | État de la demande et de la zone publique | Demande toujours `published`. Page 3 absente de `app.publication_page` et de `pub.page` (publication en E11.7b). `canarie11f` absent de `pub.search_entry`. | | |
| 5 | Journal : `$SQL_PRIV "SELECT operation, actor_system, details FROM app.audit_log WHERE object_id = '<REQ>' ORDER BY seq DESC LIMIT 1"` | `PUBLICATION_CHECKED`, acteur `system:future-pages`, compteurs seulement. | | |
| 6 | Ben archive la page 4 (adresse e-mail) | Une campagne pour la page 4, `failed` ou `uncertain`. Aucun nouveau `PublicationPageReady`. Toujours une seule campagne pour la page 3 (pas de doublon au second passage). | | |
| 7 | `$SQL_PRIV "SELECT event, publication_id, details FROM app.publication_history WHERE request_id = '<REQ>' ORDER BY occurred_at DESC LIMIT 1"` | `CHECK_FAILED`, `publication_id` = `PUB`, `details` = `page_id`, `run_id`, `outcome` ; jamais l'adresse. | | |
| 8 | Ben lit ses notifications (`GET /api/v1/notifications`) | Une notification `publication_needs_correction`, objet `publication_request` `REQ`, paramètres `page_id` et `page_number` = 4. Aucun e-mail dans Mailpit (copie par e-mail désactivée par défaut, H-31). | | |
| 9 | État après l'échec | La demande reste `published`. Les pages 1 et 2 sont toujours en ligne (`pub.page`, catalogue public). | | |
| 10 | Couper le réglage : `$SQL_PRIV "UPDATE app.organization SET settings = settings \|\| '{\"publication.auto_publish_future_pages\": false}' WHERE slug = '<org>'"`, puis archiver la page 5 | Aucune campagne pour la page 5. Remettre ensuite le réglage à `true`. | | |
| 11 | Autre document publié avec `include_future_pages = false`, ou avec un périmètre restreint à une page : archiver une nouvelle page | Aucune campagne de page. | | |
| 12 | Faille INV-11 : sur un troisième document au périmètre `document`, arrêter le worker par défaut (`docker stop kimoko-worker-default`), autoriser la demande, archiver une nouvelle page, puis relancer le worker (`docker start kimoko-worker-default`) | La demande passe `ready` puis `published`. La page archivée pendant la campagne est **absente** de `app.publication_page` et de `pub.page`. | | |
| 13 | Après l'étape 12 | Le job `publication.on_publication_published` est `succeeded`, et une campagne de page existe pour cette page (rattrapage). | | |
| 14 | Chercher `canarie11f`, `canarie11g` et `canarie11h` dans `kimoko_public` et dans `docker logs` des workers et de `public-api` | Aucune occurrence (INV-9). | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. À défaut, remettre `publication.auto_publish_future_pages` à `true`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.7a-future-page-checks | | non jouée | Écrite avec la tâche (démos en pause). La publication de la page qui passe viendra en E11.7b. |
