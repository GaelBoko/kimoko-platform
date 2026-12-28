# RCT-E12-07 — Traiter un signalement

| | |
|---|---|
| Tâche | E12.2b |
| Version minimale | `main` après fusion d'E12.2b |
| Durée | ~30 min |
| Règles vérifiées | H-12, SEC-16, DB-13, INV-4, INV-5, INV-6, R17, ADR 0086 |

## Objectif

Vérifier que l'administrateur de l'organisation traite les signalements relevés (RCT-E12-06). Points contrôlés :

- lui seul voit la file, et jamais le contact du visiteur ;
- un signalement se traite une fois, avec une résolution écrite ;
- le contact est effacé au traitement (SEC-16) ;
- l'action `suspend` ou `withdraw` change l'état de la publication, la résolution servant de motif ;
- une action impossible laisse le signalement ouvert ;
- ni le message, ni le contact, ni la résolution n'entrent dans le journal.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Deux signalements relevés selon RCT-E12-06 sur une publication en ligne `<PUB>` de l'organisation de Ben (auteur) ; Chloé est `org_admin` (jeton avec second facteur).
- Un membre d'une autre organisation.
- Raccourci : `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'`.

## Données

Fictives. Le message `MSG-RCT-E12-05` et la résolution `RES-RCT-E12-07 vérifiée par l'administratrice` servent de canaris.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Chloé : `GET /api/v1/publication-reports` | `200`, les deux signalements, les plus anciens d'abord : `publication_id`, `page_number`, `reason`, `message` ; `handled_at`, `handled_by`, `resolution` nuls. Aucun champ de contact. | | |
| 2 | Chloé : `GET /api/v1/publication-reports?limit=1`, puis avec le `next_cursor` reçu | Un signalement par page, dans l'ordre. `state=closed` : `422`, champ `state`. | | |
| 3 | Chloé avec un jeton sans second facteur | `403 MFA_REQUIRED`. | | |
| 4 | Ben (auteur), puis le membre de l'autre organisation : `GET /api/v1/publication-reports` | `200` avec une liste vide. | | |
| 5 | Ben : `POST /api/v1/publication-reports/<R1>/resolve` (`Idempotency-Key`, `{ "resolution": "RES-RCT-E12-07 vérifiée par l'administratrice", "action": "none" }`) | `404`. Rien ne change. | | |
| 6 | Chloé, même appel sans `Idempotency-Key` ; puis avec `"resolution": "court"` ; puis avec `"action": "delete"` | `428`, puis `422` (champ `resolution`), puis `422`. | | |
| 7 | Chloé : l'appel de l'étape 5 (action `none`) | `200` : `action: none`, `publication_state: null`, `handled_by` = Chloé. La publication reste en ligne. | | |
| 8 | `$SQL_PRIV "SELECT handled_at IS NOT NULL AS handled, resolution, reporter_contact_enc IS NULL AS erased, message FROM app.publication_report WHERE id = '<R1>'"` | Traité, résolution gardée, contact effacé, message inchangé. | | |
| 9 | Rejouer l'étape 7 avec la même clé, puis avec une autre clé | Même réponse ; puis `409 REPORT_ALREADY_HANDLED`. | | |
| 10 | `GET /api/v1/publication-reports?state=handled` | `R1` seul ; la file ouverte ne contient plus que `R2`. | | |
| 11 | Retirer la publication par la base de développement, puis Chloé : `resolve` de `R2` avec `"action": "suspend"` | `409 PUBLICATION_INVALID_TRANSITION`. `R2` reste ouvert, contact gardé. (Sauter cette étape pour jouer l'étape 12 sur la même publication, ou la jouer en dernier.) | | |
| 12 | Publication en ligne : Chloé, `resolve` de `R2` avec `"action": "suspend"` | `200`, `publication_state: suspended`. Le portail répond `404` (RCT-E12-02). | | |
| 13 | `$SQL_PRIV "SELECT event, details FROM app.publication_history WHERE event = 'SUSPENDED'"` | `details.reason` = la résolution de l'étape 12 ; acteur Chloé. | | |
| 14 | `$SQL_PRIV "SELECT operation, object_type, details FROM app.audit_log WHERE operation IN ('PUBLICATION_REPORT_HANDLED', 'PUBLICATION_SUSPENDED')"` | Deux `PUBLICATION_REPORT_HANDLED` (`publication_id`, `reason`, `action`, `resolution_length`) et un `PUBLICATION_SUSPENDED`. Ni `MSG-RCT-E12-05`, ni le contact, ni `RES-RCT-E12-07`. `make audit-verify` reste vert. | | |
| 15 | Canaris : `docker logs kimoko-api` | Aucune occurrence de `MSG-RCT-E12-05`, du contact ni de `RES-RCT-E12-07`. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E12.2b-handle-reports | | non jouée | Écrite avec la tâche (démos en pause). |
