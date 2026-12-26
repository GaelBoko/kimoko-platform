# RCT-E11-14 — Décider sur une page future bloquée

| | |
|---|---|
| Tâche | E11.7c |
| Version minimale | `main` après fusion d'E11.7c |
| Durée | ~40 min |
| Règles vérifiées | R15, H-03, H-31, INV-5, INV-6, INV-11, ADR 0079, ADR 0080, ADR 0081 |

## Objectif

Vérifier qu'une page future bloquée par sa campagne (RCT-E11-11) peut être débloquée par une décision humaine, sans que la demande change d'état :

- `GET /publication-requests/{id}` montre où en est chaque page future ;
- une levée de doute sur un résultat `uncertain` envoie la page au publisher ;
- un résultat `failed` ne se lève jamais ;
- un nouveau contrôle de la page rejoue sa campagne ;
- les refus sont explicites, et aucun texte privé ne sort.

## Prérequis

- `make dev`, `make migrate` et `make seed`. Les workers `default` et `publisher` tournent (`docker ps --filter name=kimoko-worker`).
- Ben (auteur) et un document « Mouyondzi » publié **en entier** (`include_future_pages = true`), comme dans RCT-E11-04.
- Raccourcis SQL : `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.
- `REQ` : l'identifiant de la demande. `PUB` : celui de la publication.

## Données

Fictives :

- page 3 : un bloc PDF dont les propriétés cachées ne s'effacent pas entièrement (règle `hidden_metadata.strip` `uncertain`), avec le texte `canarie14a` ;
- page 4 : un bloc de texte qui contient `ben.canarie14b@example.org` (contrôle `failed`).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben archive la page 3 | Campagne de la page `uncertain`. La page 3 est absente de `pub.page`. Ben reçoit `publication_needs_correction`. | | |
| 2 | `GET /api/v1/publication-requests/<REQ>` | `future_pages` contient la page 3 : `state` = `blocked`, `can_recheck` = vrai. Dans `last_check_run`, un résultat `uncertain` bloquant porte `overridable` = vrai. La demande est `published`. Aucune trace de `canarie14a`. | | |
| 3 | `POST /api/v1/publication-check-results/<id du résultat>/override` (`Idempotency-Key`, `{ "reason": "Propriétés vérifiées à la main." }`) | `200`, `page_id` = page 3, `page_ready` = vrai, `request_state` = `published`. | | |
| 4 | Job du publisher : `$SQL_PRIV "SELECT status FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.add_future_page' ORDER BY id DESC LIMIT 1"` | `succeeded`. La page 3 est dans `pub.page` et sur le portail. | | |
| 5 | `$SQL_PRIV "SELECT event, actor_id, details FROM app.publication_history WHERE request_id = '<REQ>' ORDER BY occurred_at DESC LIMIT 2"` | `PAGE_ADDED` puis `CHECK_OVERRIDDEN`. `actor_id` de `CHECK_OVERRIDDEN` = Ben ; `details` porte `page_id`, `run_id`, `result_id`, `policy_code`, `page_ready`, sans la raison. | | |
| 6 | Journal : `$SQL_PRIV "SELECT details FROM app.audit_log WHERE operation = 'PUBLICATION_CHECK_OVERRIDDEN' ORDER BY seq DESC LIMIT 1"` | `page_id`, `reason_length`, `page_ready`. Jamais le texte de la raison. | | |
| 7 | Ben archive la page 4, puis tente de lever son résultat `failed` | `409 CHECK_NOT_OVERRIDABLE`, `extensions.reason` = `not_uncertain` (INV-11). La page 4 reste `blocked`. | | |
| 8 | Ben désactive dans l'administration une règle **non bloquante** qui ne concerne pas la page 4, puis `POST /api/v1/publication-requests/<REQ>/pages/<page 4>/recheck` | `202`, `state` = `checking`. Le job `publication.on_page_recheck_requested` est `succeeded`. Nouvelle campagne `failed`, nouvelle entrée `CHECK_FAILED`, nouvelle notification. La page 4 n'est pas en ligne. | | |
| 9 | Relancer le même appel pendant que le job tourne (worker `default` arrêté : `docker stop kimoko-worker-default`) | `409 PUBLICATION_INVALID_TRANSITION`, `extensions.reason` = `run_in_progress`. Relancer ensuite le worker (`docker start kimoko-worker-default`). | | |
| 10 | Nouveau contrôle de la page 3, déjà publiée | `409`, `reason` = `page_published`. | | |
| 11 | `$SQL_PRIV "UPDATE app.publication_request SET include_future_pages = false WHERE id = '<REQ>'"`, puis nouveau contrôle de la page 4 | `409`, `reason` = `future_pages_off`. Remettre ensuite `include_future_pages` à `true`. | | |
| 12 | Nouveau contrôle avec l'identifiant d'une page d'un autre document, puis avec un membre d'une autre organisation | `404` dans les deux cas (INV-5). | | |
| 13 | Chercher `canarie14a` et `canarie14b` dans `app.audit_log`, `app.publication_history`, `app.outbox_event` et `docker logs` des workers | Aucune occurrence. `canarie14b` est absent de `kimoko_public`. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. À défaut, réactiver la règle désactivée à l'étape 8 et remettre `include_future_pages` à `true`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.7c-future-page-decision | | non jouée | Écrite avec la tâche (démos en pause). |
