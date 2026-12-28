# RCT-E12-12 — Mention publique d'une page retirée

| | |
|---|---|
| Tâche | E12.4b2 |
| Version minimale | `main` après fusion d'E12.4b2 |
| Durée | ~40 min |
| Règles vérifiées | H-02, H-23, INV-1, INV-2, INV-3, INV-6, INV-8, INV-9, ADR 0090 |

## Objectif

Vérifier qu'une fois son retrait exécuté, une page publiée est remplacée sur le portail par sa mention de retrait, au même numéro, sans plus rien de son contenu. Vérifier aussi qu'un bloc dont la seule source était cette page s'affiche « Non sourcé ».

## Prérequis

- `make dev`, `make migrate` et `make seed` ; les workers `default` et `publisher` tournent.
- Ben (auteur), Dan (`org_admin`) et Cleo (archiviste), avec un second facteur (RCT-E12-10).
- Un document « Mouyondzi » publié **en entier**, avec trois pages archivées :
  - la page 2 porte le texte `canarie124b2` ;
  - la page 3 est un erratum de la page 2 ;
  - un bloc de la page 1 a pour **seule** source la page 2 (source de type page archivée, RCT-E4-06).
- `PUB` désigne la publication.
- Raccourcis : `API`, `PUBURL`, `SQL_PRIV`, `SQL_PUB` comme dans RCT-E12-02.

## Données

Fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Avant : portail des pages 1 à 3, `curl -sk "$PUBURL/search?q=canarie124b2"`, `$SQL_PUB "SELECT number, is_withdrawn_notice, errata_page_number, corrects_page_number FROM pub.page ORDER BY number"`, `$SQL_PUB "SELECT public_page_count FROM pub.publication"` | Trois pages, renvois 2 ↔ 3, la recherche trouve la page 2, compte 3 ; le bloc sourcé de la page 1 n'est pas « Non sourcé ». | | |
| 2 | Retirer la page 2 : Ben demande le retrait avec la mention « Page retirée le 28/12/2026 — motif : données personnelles. », puis Dan et Cleo approuvent (RCT-E12-10) | La seconde approbation répond `200`, `state` = `executed`. | | |
| 3 | Attendre, puis `$SQL_PRIV "SELECT status FROM procrastinate.procrastinate_jobs WHERE task_name = 'publication.on_page_withdrawn' ORDER BY id DESC LIMIT 1"` | `succeeded`. Aucun texte de page ni mention dans `docker logs kimoko-worker-publisher`. | | |
| 4 | Portail, page 2 ; `curl -sk $PUBURL/publications/<org>/<slug>/pages/2` | `200` : la mention seule, `withdrawn_notice` rempli, `blocks` vide, aucun titre, aucun fichier ni téléchargement ; la citation et le numéro sont ceux de la page. | | |
| 5 | Recherche `canarie124b2` sur le portail et l'API publique | Aucun résultat. | | |
| 6 | `$SQL_PUB` (requête de l'étape 1) | Page 2 : `is_withdrawn_notice` vrai ; aucun renvoi vers la page 2 ni depuis elle ; `public_page_count` = 2. | | |
| 7 | Portail, page 1 | Le bloc dont la seule source était la page 2 affiche « Non sourcé » (décision C). | | |
| 8 | Bucket `public` sous `<organization_id>/<PUB>/` | Plus aucun objet de la page 2 ; ceux des pages 1 et 3 présents. | | |
| 9 | OAI-PMH `ListRecords` | L'enregistrement est servi, sans `canarie124b2`, avec une date mise à jour. | | |
| 10 | Historique : `$SQL_PRIV "SELECT event, actor_id, details FROM app.publication_history WHERE publication_id = '<PUB>' ORDER BY occurred_at DESC LIMIT 1"` | `PAGE_REMOVED`, sans acteur, `details` : `page_id`, `number` = 2, `cause` = `page_withdrawn`, `withdrawal_id`. | | |
| 11 | Journal : `$SQL_PRIV "SELECT actor_system, details FROM app.audit_log WHERE operation = 'PUBLICATION_PAGE_REMOVED'"` | Une ligne, acteur `system:page-withdrawal` ; ni mention, ni motif, ni texte. | | |
| 12 | Zone privée : `$SQL_PRIV "SELECT count(*) FROM app.block_source"` avant et après | Inchangé : rien n'est écrit dans la zone privée pour la décision C. | | |
| 13 | La page archivée : `$SQL_PRIV "SELECT state, number, sealed_hash FROM app.page WHERE document_id = '<DOC>' ORDER BY number"` | Page 2 `withdrawn`, même numéro et même empreinte (INV-1, INV-2). | | |
| 14 | Rejouer le job | Rien ne change : pas de seconde ligne `PAGE_REMOVED`. | | |
| 15 | `uv run kimoko publisher rebuild --org <slug>` | Même état public qu'aux étapes 4 à 7 : la mention revient, le bloc reste « Non sourcé ». | | |
| 16 | **Publication suspendue.** Sur une autre publication à deux pages, suspendre (RCT-E12-02), retirer une page, puis reprendre | Pendant la suspension, seule la zone privée change ; après la reprise, la mention est en ligne au numéro de la page. | | |
| 17 | **Dernière page.** Sur une publication à une page, retirer la page | Publication `withdrawn` par le système, historique `WITHDRAWN` avec `details.cause` = `page_withdrawn`, portail `404`. | | |
| 18 | Chercher `canarie124b2` dans `kimoko_public`, le bucket `public`, `app.audit_log` et `docker logs` des workers | Aucune occurrence. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique
| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
