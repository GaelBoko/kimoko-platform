# RCT-E10-03 — Lever un contrôle incertain

| | |
|---|---|
| Tâche | E10.4a |
| Version minimale | `main` après fusion d'E10.4a |
| Durée | ~20 min |
| Règles vérifiées | INV-11, DOM-07, DB-17, API-04, ADR 0064 |

## Objectif

Vérifier qu'une personne autorisée peut lever un résultat `uncertain` bloquant de la dernière campagne, que la demande passe alors à `ready` seulement si plus rien ne bloque, qu'aucun `failed`, `error` ou `skipped` ne se lève, et que le texte de la raison n'entre jamais dans le journal.

## Prérequis

- `make dev` et `make seed` ; un worker `default` qui tourne.
- Jetons : Ben (auteur), Ada (autre auteur), Dan (administrateur, avec et sans second facteur), un auteur d'une autre organisation.
- Une demande en `needs_correction` dont `hidden_metadata.strip` est `uncertain` (photo JPEG avec EXIF, voir RCT-E10-02 étape 10b) et dont les autres règles bloquantes sont `passed`. Noter l'`id` de ce résultat dans `last_check_run.results`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `POST /publication-check-results/{id}/override` sans `Idempotency-Key` | 428. | | |
| 2 | Ben : avec `reason` de 5 caractères, puis de 1001 | 422 `VALIDATION_ERROR`, champ `reason`. | | |
| 3 | Ada, l'auteur d'une autre organisation : même appel avec une raison valide | 404. Un identifiant inventé : 404. | | |
| 4 | Dan sans second facteur | 403 `MFA_REQUIRED`. | | |
| 5 | Ben : raison valide (contenant `canarie10`) | 200, `overridden` vrai, `overridden_by` = Ben, `request_state = ready`. | | |
| 6 | `GET` de la demande | `state = ready`, `last_check_run.ready` vrai, le résultat reste `uncertain` avec `overridden` vrai et `overridable` faux. | | |
| 7 | Rejouer l'appel avec la même clé | La même réponse, une seule entrée de journal. | | |
| 8 | Appel avec une autre clé sur le même résultat | 409 `PUBLICATION_INVALID_TRANSITION` (la demande est `ready`). | | |
| 9 | Une demande où un résultat est `failed` (ou `error`, `skipped`) : appeler `override` dessus | 409 `CHECK_NOT_OVERRIDABLE`, `reason = not_uncertain`. Aucune levée en base. | | |
| 10 | Une demande avec deux résultats `uncertain` : lever le premier | 200, `request_state = needs_correction`. Lever le second : 200, `ready`. | | |
| 11 | Une demande à corriger : `recheck`, puis tenter de lever un résultat de la **première** campagne | 409 `CHECK_NOT_OVERRIDABLE`, `reason = not_latest_run`. Les résultats de la nouvelle campagne ne sont pas levés. | | |
| 12 | Journal d'audit | `PUBLICATION_CHECK_OVERRIDDEN` avec `result_id`, `policy_code`, `reason_length`, `from_state`, `to_state` ; aucune trace de `canarie10`, ni dans l'outbox. | | |
| 13 | Outbox (E11.3b1) : `SELECT event_type, payload FROM app.outbox_event WHERE aggregate_id = '<id de la demande>' ORDER BY occurred_at` | Une ligne `PublicationReady` (`request_id`, `document_id`, `run_id` de la dernière campagne) après la levée de l'étape 5, une seule malgré le rejeu de l'étape 7 ; pour la demande de l'étape 10, aucune après la première levée (`needs_correction`), une après la seconde. Aucune trace de la raison. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 22/12/2026 | task/E10.4a-publication-override | non jouée | Couverte par `test_override.py`, `test_publication_override_api.py` et l'extension d'INV-11. |
| 23/12/2026 | task/E11.3b1-publication-ready | non jouée | Étape 13 ajoutée : l'événement `PublicationReady` (ADR 0072). |
