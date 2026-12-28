# RCT-E12-09 — Demander le retrait d'une page archivée

| | |
|---|---|
| Tâche | E12.4a |
| Version minimale | `main` après fusion d'E12.4a |
| Durée | ~40 min |
| Règles vérifiées | H-02, INV-1, INV-4, INV-5, INV-6, DB-15, DOM-14, ADR 0088 |

## Objectif

Vérifier qu'une demande de retrait exceptionnel d'une page archivée est créée par une personne autorisée, approuvée par deux personnes distinctes (siège administrateur et siège archiviste), que la seconde approbation exécute le retrait (état `executed`, depuis E12.4b, ADR 0089 ; détail dans RCT-E12-10), que le demandeur n'approuve sa propre demande que s'il est seul dans le rôle (décision B), et que le journal ne garde ni les textes ni le contenu.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Dans une même organisation : Ben (auteur), Ada (auteur d'autres documents), Awa (unique archiviste), Dan (administrateur), Eve (membre sans rôle) ; Fay, membre d'une autre organisation. Awa et Dan se connectent avec le second facteur.
- Trois pages archivées de Ben : `P1` (texte `canarie124a`), `P2` et `P3` (pour l'annulation, étape 17). Un brouillon de Ben : `BR`.
- Raccourcis : `API=https://app.kimoko.localhost/api/v1` ; `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'`. Chaque `POST` porte une `Idempotency-Key` nouvelle, sauf indication contraire.

## Données

Fictives. Motif : « Une décision de justice impose le retrait de cette page. » Mention publique : « Page retirée sur décision de justice. »

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Relever la page : `$SQL_PRIV "SELECT id, state, number, sealed_hash FROM app.page WHERE id = '<P1>'"` | `archived`, un numéro, une empreinte. Garder ces valeurs. | | |
| 2 | Ada, Eve, puis Fay (son organisation) : `POST $API/pages/<P1>/withdrawal-requests` avec `{ "reason_code": "legal_obligation", "reason_text": "<motif>", "public_notice": "<mention>" }` | `404` pour les trois. Aucune ligne dans `app.page_withdrawal`. | | |
| 3 | Ben, sur `BR` | `409 PAGE_NOT_ARCHIVED`. | | |
| 4 | Ben, sur `P1`, avec `"reason_text": "court"` et `"public_notice": "bref"` | `422 VALIDATION_ERROR`, champs `reason_text` et `public_notice`. | | |
| 5 | Ben, sur `P1`, avec `"reason_code": "sacred_knowledge"` et `"crypto_shred": true` | `422 VALIDATION_ERROR`, champ `crypto_shred`. | | |
| 6 | Ben, sur `P1`, avec le motif et la mention valides | `201` : `state` = `awaiting_approvals`, `approvals` = `{ org_admin: null, archivist: null }`, `can.cancel` vrai. Noter `W1`. La réponse ne contient pas `canarie124a`. | | |
| 7 | Dan, même appel sur `P1` | `409 WITHDRAWAL_ALREADY_OPEN`. | | |
| 8 | `GET $API/withdrawal-requests` par Ben, Awa, Ada, puis `GET $API/withdrawal-requests/<W1>` par Ada et par Fay | Ben et Awa voient `W1` ; Ada a une liste vide ; détail `404` pour Ada et Fay. | | |
| 9 | Ben : `POST $API/withdrawal-requests/<W1>/approve` | `403` : un auteur n'approuve pas. | | |
| 10 | Dan : `POST .../approve` sans `Idempotency-Key` | `428 IDEMPOTENCY_KEY_REQUIRED`. | | |
| 11 | Dan : `POST .../approve` | `200`, `approvals.org_admin.id` = Dan, `state` = `awaiting_approvals`. | | |
| 12 | Dan de nouveau (nouvelle clé) | `403 WITHDRAWAL_APPROVAL_INVALID` : une personne, une approbation. | | |
| 13 | Awa : `POST .../approve` | `200`, `state` = `executed`, `executed_at` renseigné : la seconde approbation exécute le retrait (E12.4b, ADR 0089 ; suite dans RCT-E12-10). | | |
| 14 | Reprendre l'étape 1 | État `withdrawn`, même numéro, même empreinte (INV-1) ; plus aucun contenu lisible par Ben (quarantaine, RCT-E12-10). | | |
| 15 | `$SQL_PRIV "SELECT operation, details FROM app.audit_log WHERE object_type = 'page_withdrawal' ORDER BY seq"` | `PAGE_WITHDRAWAL_REQUESTED` (`page_id`, `document_id`, `reason_code`, `crypto_shred`) puis deux `PAGE_WITHDRAWAL_APPROVED` (`seat`, `requester_approved` faux). **Jamais** le motif, la mention ni `canarie124a`. | | |
| 16 | **Décision B, unique titulaire du rôle.** Awa demande le retrait de `P2` ; Dan approuve ; Awa approuve | `200`, `state` = `executed`. Le dernier `PAGE_WITHDRAWAL_APPROVED` porte `requester_approved` vrai. | | |
| 17 | Awa, qui a fait la demande de `P2`, l'annule : `POST $API/withdrawal-requests/<W2>/cancel` | `409 WITHDRAWAL_ALREADY_EXECUTED` : un retrait exécuté ne s'annule plus. Pour vérifier l'annulation, jouer cette étape sur une demande de `P3` approuvée une seule fois : `200`, `state` = `cancelled`, journal `PAGE_WITHDRAWAL_CANCELLED`. | | |
| 18 | **Décision B, rôle partagé.** Donner le rôle `archivist` à un second membre (Gus, écran Membres). Awa demande de nouveau le retrait de `P2` ; Awa tente d'approuver | `403 WITHDRAWAL_APPROVAL_INVALID`. Gus approuve : `200`, `approvals.archivist.id` = Gus. | | |
| 19 | Awa, qui n'a pas demandé `W1` : `POST $API/withdrawal-requests/<W1>/cancel` | `403` : seuls le demandeur et l'administrateur annulent. | | |
| 20 | Ben annule `W1`, puis Dan rejoue l'annulation (nouvelle clé), puis Dan tente d'approuver | `200 cancelled` ; puis `200` sans changement (une seule ligne `PAGE_WITHDRAWAL_CANCELLED`) ; puis `403 WITHDRAWAL_APPROVAL_INVALID`. | | |
| 21 | `GET $API/withdrawal-requests?state=open` par Dan | Seule la demande de l'étape 18 ; `W1` et la première de `P2` sont `cancelled`. | | |
| 22 | Chercher `canarie124a`, le motif et la mention dans `app.audit_log`, `app.outbox_event` et `docker logs kimoko-api` | Aucune occurrence. Le motif et la mention ne sont que dans `app.page_withdrawal`. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`. Une demande n'est jamais supprimée ; pour rejouer, annuler la demande ouverte puis en créer une autre.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.4a-withdrawal-requests | | non jouée | Écrite avec la tâche (démos en pause). |
