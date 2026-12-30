# RCT-E12-13 — Lire une page retirée en quarantaine

| | |
|---|---|
| Tâche | E12.4b3 |
| Version minimale | `main` après fusion d'E12.4b3 |
| Durée | ~25 min |
| Règles vérifiées | H-02, INV-4, INV-5, INV-6, INV-8, INV-9, SEC-01, ADR 0090 |

## Objectif

Vérifier que le contenu d'une page retirée n'est lu que par les deux personnes qui ont approuvé son retrait, que chacune de leurs lectures est journalisée, et que tous les autres lecteurs ne voient que la mention de retrait. Vérifier aussi qu'un bloc dont la seule source est la page retirée s'affiche « Non sourcé » dans l'espace privé.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Ben (auteur), Dan (`org_admin`) et Cleo (archiviste), Dan et Cleo avec un second facteur (RCT-E12-10) ; Gus, second archiviste de la même organisation, qui n'approuve rien ; Fay, membre d'une autre organisation.
- Un document de Ben avec deux pages archivées :
  - la page 2 porte le texte `canarie124b3` ;
  - un bloc de la page 1 a pour **seule** source la page 2 (source de type page archivée, RCT-E4-06).
- Le retrait de la page 2 est exécuté : Ben l'a demandé avec la mention « Page retirée le 28/12/2026 — motif : données personnelles. », Dan puis Cleo l'ont approuvé (RCT-E12-10).
- Raccourcis : `API` et `SQL_PRIV` comme dans RCT-E12-02 ; `TOKEN_<prénom>` le jeton de chacun.

## Données

Fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `curl -sk -H "Authorization: Bearer $TOKEN_BEN" -H "X-Organization-Id: <org>" $API/pages/<page 2>` | `200`, `state` = `withdrawn`, `withdrawal.public_notice` = la mention, `withdrawal.quarantine_read` = `false`, `blocks` vide ; `canarie124b3` absent de la réponse. | | |
| 2 | Même requête avec Gus | Même résultat qu'à l'étape 1 : un archiviste qui n'a pas approuvé ne lit pas le contenu. | | |
| 3 | Même requête avec Fay (son organisation) | `404`. | | |
| 4 | Même requête avec Dan, puis avec Cleo | `200`, `withdrawal.quarantine_read` = `true`, `blocks` rempli, `canarie124b3` présent. | | |
| 5 | Journal : `$SQL_PRIV "SELECT actor_id, details FROM app.audit_log WHERE operation = 'PAGE_QUARANTINE_READ' ORDER BY seq"` | Deux lignes, Dan puis Cleo ; `details` : `withdrawal_id` et `document_id` seulement, ni texte ni mention. Aucune ligne pour Ben, Gus ni Fay. | | |
| 6 | Dan, sans second facteur, refait l'étape 4 | `MFA_REQUIRED` dès la lecture de la page (avant la quarantaine) : le contenu n'est jamais montré sans le second facteur. | | |
| 7 | Dan : lien de téléchargement d'un fichier de la page 2, `GET $API/pages/<page 2>/files/<file>:download-url` (si la page a un fichier) | `200` ; une ligne `PAGE_QUARANTINE_READ` avec `file_id`. Avec Ben ou Gus : `404`. | | |
| 8 | Ben : `GET $API/pages/<page 1>` | Le bloc dont la seule source était la page 2 a `unsourced` = `true` (« Non sourcé », décision C). | | |
| 9 | `$SQL_PRIV "SELECT count(*) FROM app.block_source"` avant et après l'étape 8 | Inchangé : la lecture n'écrit rien. | | |
| 9 bis | Ben demande la publication du document de la page 1 (RCT-E10-01), puis lit les résultats des contrôles | Le contrôle `sources.unsourced` compte le bloc de l'étape 8. | | |
| 10 | Une page archivée quelconque : `GET $API/pages/<page>` | `withdrawal` = `null`. | | |
| 11 | Chercher `canarie124b3` dans `app.audit_log` et `docker logs kimoko-api` | Aucune occurrence. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed`.

## Historique
| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
