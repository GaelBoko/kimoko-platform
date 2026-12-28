# RCT-E12-10 — Exécuter le retrait d'une page archivée

| | |
|---|---|
| Tâche | E12.4b1 |
| Version minimale | `main` après fusion d'E12.4b1 |
| Durée | ~25 min |
| Règles vérifiées | H-02, INV-1, INV-2, INV-6, INV-9, ADR 0089 |

## Objectif

Vérifier que la seconde approbation d'une demande de retrait l'exécute dans la même transaction : la page passe à `withdrawn` sans qu'aucune autre colonne ne change, son numéro reste réservé, le contenu n'est plus servi, le journal et l'évènement ne portent que des identifiants et des codes.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Les personnes de RCT-E12-09 : Ben (auteur), Awa (archiviste), Dan (administrateur), Fay (autre organisation). Awa et Dan se connectent avec le second facteur.
- Une page archivée de Ben, `P3`, numéro `n`, dont un bloc texte contient `canarie124b`.
- Raccourcis : `API=https://app.kimoko.localhost/api/v1` ; `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'`. Chaque `POST` porte une `Idempotency-Key` nouvelle.

## Données

Fictives. Motif : « Une personne citée demande l'effacement de ses données. » Mention publique : « Page retirée à la demande d'une personne citée. »

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `$SQL_PRIV "SELECT state, number, sealed_hash, archived_at FROM app.page WHERE id = '<P3>'"` | `archived`, numéro `n`. Garder ces valeurs. | | |
| 2 | Ben : `POST $API/pages/<P3>/withdrawal-requests` avec `{ "reason_code": "personal_data", "reason_text": "<motif>", "public_notice": "<mention>" }` | `201`, `awaiting_approvals`. Noter `W3`. | | |
| 3 | Dan : `POST $API/withdrawal-requests/<W3>/approve` | `200`, `awaiting_approvals`. Reprendre l'étape 1 : rien n'a changé. | | |
| 4 | Awa : `POST .../approve` | `200`, `state` = `executed`, `executed_at` renseigné, `can` = `{ approve: false, cancel: false }`. | | |
| 5 | Reprendre l'étape 1 | `withdrawn`, même numéro `n`, même empreinte, même date d'archivage (INV-1, INV-2). | | |
| 6 | Dan : `POST .../approve` ; Ben : `POST $API/withdrawal-requests/<W3>/cancel` | `409 WITHDRAWAL_ALREADY_EXECUTED` pour les deux. | | |
| 7 | `GET $API/pages/<P3>` par Ben, Dan et Awa | `200`, `state` = `withdrawn`, `blocks` = `[]`. Jamais `canarie124b`. Par Fay : `404`. | | |
| 8 | Ben : nouvelle demande de retrait sur `P3` | `409 PAGE_NOT_ARCHIVED` : le retrait est définitif. | | |
| 9 | Ben : archiver une nouvelle page du même document | Elle prend le numéro `n + 1` ou plus, jamais `n` (INV-2). | | |
| 10 | Ben : chercher `canarie124b` dans ses archives (écran Recherche ou `GET $API/search?q=canarie124b`) | Aucun résultat. | | |
| 11 | `$SQL_PRIV "SELECT operation, details FROM app.audit_log WHERE object_id = '<P3>' AND operation = 'PAGE_WITHDRAWN'"` | Une ligne : `withdrawal_id` = `W3`, `document_id`, `reason_code` = `personal_data`, `crypto_shred` faux. | | |
| 12 | `$SQL_PRIV "SELECT payload FROM app.outbox_event WHERE event_type = 'PageWithdrawn'"` | Une ligne : `page_id`, `document_id`, `withdrawal_id`, `reason_code`, `crypto_shred`. | | |
| 13 | Chercher `canarie124b`, le motif et la mention dans `app.audit_log`, `app.outbox_event` et `docker logs kimoko-api` | Aucune occurrence. | | |

## Limites connues

La mention publique au numéro de la page et l'accès des approbateurs au contenu en quarantaine arrivent avec E12.4b2 ; l'effacement cryptographique avec E12.4c.

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. Une page retirée ne revient jamais à l'état archivé.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.4b-withdrawal-execution | | non jouée | Écrite avec la tâche (démos en pause). |
