# RCT-E11-12 — Publier une page future dans la publication en ligne

| | |
|---|---|
| Tâche | E11.7b |
| Version minimale | `main` après fusion d'E11.7b |
| Durée | ~40 min |
| Règles vérifiées | R15, H-03, INV-3, INV-6, INV-9, INV-11, INV-12, ADR 0072 (décision 8), ADR 0073, ADR 0080 |

## Objectif

Vérifier qu'une page future dont la campagne est `passed` (RCT-E11-11) est ajoutée par le publisher à la publication en ligne, sans nouvelle validation humaine :

- la page apparaît sur le portail et dans la recherche publique ;
- les pages déjà publiées ne changent pas ;
- un bloc sacré n'est jamais publié ;
- les renvois d'erratum sont posés dans les deux sens ;
- `publisher rebuild` refait ensuite le même état ;
- une page bloquée, ou un choix coupé entre la campagne et le job, n'ajoute rien.

## Prérequis

- `make dev`, `make migrate` et `make seed`. Les workers `default` et `publisher` tournent (`docker ps --filter name=kimoko-worker`).
- Ben (auteur) et un document « Mouyondzi » publié **en entier** : demande au périmètre `document`, `include_future_pages = true`, menée à `published` comme dans RCT-E11-04. Le document a deux pages archivées et n'est pas scellé.
- Raccourcis SQL : `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`.
- `REQ` : l'identifiant de la demande. `PUB` : celui de la publication (`SELECT id FROM app.publication WHERE request_id = '<REQ>'`). La publication `pub` porte le même identifiant.

## Données

Fictives :

- page 3 : un bloc de texte `canarie12a` ;
- page 4 : erratum de la page 1, un bloc de texte `canarie12b` ;
- page 5 : un bloc de texte `canarie12c` et un bloc de texte `canarie12s` marqué **sacré** ;
- page 6 : un bloc de texte qui contient `ben.canarie12d@example.org` (contrôle non passé).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Noter l'état public : `$SQL_PUB "SELECT public_page_count, updated_at FROM pub.publication WHERE id = '<PUB>'"` et `$SQL_PUB "SELECT number, row_to_json(p) FROM pub.page p WHERE publication_id = '<PUB>' ORDER BY number"` | Deux pages, `public_page_count` = 2. | | |
| 2 | Ben ajoute puis archive la page 3 | Une campagne de page `passed` (RCT-E11-11, étape 2), puis le job `publication.add_future_page` `succeeded` : `$SQL_PRIV "SELECT status FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.add_future_page' ORDER BY id DESC LIMIT 1"`. | | |
| 3 | Zone publique | `pub.page` a les numéros 1, 2, 3 ; `public_page_count` = 3 ; `updated_at` a avancé, ainsi que le `datestamp` de `pub.oai_record`. Les lignes des pages 1 et 2 sont identiques à l'étape 1. | | |
| 4 | Portail : ouvrir la publication, puis chercher `canarie12a` | La page 3 est affichée à la suite, avec sa citation `…/p/3`. La recherche la trouve. | | |
| 5 | Zone privée : `$SQL_PRIV "SELECT event, details FROM app.publication_history WHERE request_id = '<REQ>' ORDER BY occurred_at DESC LIMIT 1"` | `PAGE_ADDED` : `page_id`, `run_id`, `number` = 3, `is_full_page`, `file_count` ; aucun texte. La demande reste `published`. | | |
| 6 | Journal : `$SQL_PRIV "SELECT operation, actor_system, object_id, details FROM app.audit_log ORDER BY seq DESC LIMIT 1"` | `PUBLICATION_PAGE_ADDED`, acteur `system:publisher`, objet `PUB`, identifiants et compteurs seulement. | | |
| 7 | Rejeu : remettre le job à `todo` (`$SQL_PRIV "UPDATE procrastinate.procrastinate_jobs SET status = 'todo' WHERE id = <id du job de l'étape 2>"`) et attendre | Job `succeeded`, journal `publication_page_skipped`. Aucune ligne de plus dans `app.publication_page`, `pub.page` ou `app.publication_history`. | | |
| 8 | Ben ajoute la page 4 comme **erratum de la page 1** et l'archive | Page 4 en ligne. `$SQL_PUB "SELECT number, errata_page_number, corrects_page_number FROM pub.page WHERE publication_id = '<PUB>' ORDER BY number"` : page 1 → `errata_page_number` = 4 ; page 4 → `corrects_page_number` = 1. | | |
| 9 | Ben archive la page 5 (un bloc ordinaire, un bloc sacré) | Si la campagne passe, la page 5 est en ligne **sans** le bloc sacré : `canarie12s` est absent de `kimoko_public`, des objets du bucket `public` (nom : `KIMOKO_STORAGE_BUCKET_PUBLIC`) listés sous les clés de la page 5 (`app.public_representation`), et des journaux. `included_block_ids` de la page 5 dans `app.publication_page` ne contient pas le bloc sacré. Si la campagne ne passe pas, la page n'est pas en ligne (RCT-E11-11). | | |
| 10 | Ben archive la page 6 (adresse e-mail) | Campagne non passée : aucun job `publication.add_future_page` pour cette page. La page 6 est absente de `pub.page`. Les autres pages ne changent pas. | | |
| 11 | Choix coupé entre la campagne et le job : arrêter `kimoko-worker-publisher`, archiver une page 7 (campagne `passed`), passer `include_future_pages` à `false` (`$SQL_PRIV "UPDATE app.publication_request SET include_future_pages = false WHERE id = '<REQ>'"`), relancer le worker | Job `succeeded`, journal `publication_page_skipped`. Page 7 absente de `pub.page`. Remettre ensuite `include_future_pages` à `true`. | | |
| 12 | Reconstruction : `docker compose exec worker-publisher kimoko publisher rebuild --org <slug>` | Code 0. La publication est `rebuilt`, sans `mismatch`. `pub.page`, les renvois d'erratum et les objets du bucket sont les mêmes qu'avant (seuls `updated_at` et le `datestamp` changent). | | |
| 13 | Chercher `canarie12s` et `canarie12d` dans `kimoko_public`, dans le bucket `public` et dans `docker logs` des workers et de `public-api` | Aucune occurrence (INV-9, INV-12). | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. À défaut, remettre `include_future_pages` à `true`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.7b-add-future-page | | non jouée | Écrite avec la tâche (démos en pause). |
