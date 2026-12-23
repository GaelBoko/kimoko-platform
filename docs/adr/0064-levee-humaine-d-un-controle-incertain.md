# 0064 — Levée humaine d'un contrôle incertain

- Statut : proposé
- Date : 22/12/2026
- Tâche : E10.4a
- Règles concernées : INV-11, DB-17, DOM-07 ; API-04, ADR 0060, 0061, 0063

## Contexte

Depuis E10.3c2, une photo avec EXIF ou un PDF illisible donne un résultat `uncertain` : la demande reste en `needs_correction`. E10.1 a posé le socle d'une levée par une personne (colonnes `overridden_by`, `overridden_at`, `override_reason`, contrainte `ck_check_override_only_uncertain`, vue `v_publication_run_ready`). Il manquait le cas d'usage, ses refus et le retour de la demande vers `ready`.

## Décision

1. **Qui.** Les droits d'`authorize` (ADR 0061), autre appelant : `404`. L'auteur peut lever sa propre demande (matrice).
2. **Quoi.** Seul un résultat `uncertain`, bloquant, non encore levé, de la **dernière campagne terminée** de la demande. `failed`, `error` et `skipped` ne se lèvent jamais (INV-11). Refus `409 CHECK_NOT_OVERRIDABLE` avec `extensions.reason` (`not_uncertain`, `not_blocking`, `already_lifted`, `not_latest_run`).
3. **Quand.** La demande doit être en `needs_correction` (verrou sur le document puis sur la demande) ; sinon `409 PUBLICATION_INVALID_TRANSITION`, comme `recheck`. Cet état est vérifié avant les causes liées au résultat.
4. **Effet.** Le résultat garde son issue `uncertain` ; la décision s'ajoute. Si la campagne est prête après la levée (`LastRun.ready`, mêmes règles que la vue SQL), la demande passe `needs_correction → checking → ready` dans la même transaction (DOM-07 inchangé) ; sinon elle reste en `needs_correction`. Aucun évènement n'est écrit dans l'outbox : la campagne n'en écrit pas non plus en passant à `ready`.
5. **Raison.** 10 à 1000 caractères après suppression des espaces de bord. Le journal `PUBLICATION_CHECK_OVERRIDDEN` garde les identifiants, le code de règle, la **longueur** de la raison et les états, jamais le texte (DB-17). La raison est renvoyée dans la réponse, donc conservée pour le rejeu d'idempotence ; `GET` n'expose que `overridden` et `overridable`.
6. **Un recheck ne reporte pas les levées** (choix prudent). Chaque campagne a ses résultats ; la correction faite depuis a pu changer ce que la personne avait jugé. La personne relève donc ce qui reste incertain.

## Options écartées

- Reporter les levées d'une campagne à la suivante tant que le résultat est identique : demande de comparer des détails, et une levée sur un contenu qui a changé serait un succès non voulu.
- Lever aussi `error` ou `skipped` : viole INV-11 (une indisponibilité d'outil ne se lève pas).
- Laisser la demande en `needs_correction` après une levée complète : l'auteur devrait relancer des contrôles inutiles.

## Conséquences (code, données, migration, réversibilité)

`domain/override.py` (décision pure), `PublicationRequestService.override`, `repositories/checks.py` (`read_result`, `lift_result`), un endpoint. Aucune migration. Réversible. Le paramétrage par organisation (qui peut lever, quelles règles sont levables) vient avec E10.4b (ADR 0065).
