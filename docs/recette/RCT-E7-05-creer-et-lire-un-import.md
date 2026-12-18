# RCT-E7-05 — Créer un import et le lire

| | |
|---|---|
| Tâche | E7.3a |
| Version minimale | `main` après fusion d'E7.3a |
| Durée | ~25 min |
| Règles vérifiées | R10, R13, INV-1, INV-5, INV-6, INV-10, INV-11, API-10, ADR 0047 |

## Objectif

Vérifier, par l'API, qu'un auteur lance l'import d'un fichier sain (nouveau document ou ajout à un document), que la conversion démarre, que l'état et les aperçus se lisent, et que personne d'autre que le créateur et l'archiviste ne voit l'import.

## Prérequis

`make dev` démarré, `make migrate` et `make seed` faits ; l'image `worker-ingest` construite (`make images`) pour la conversion. Deux jetons : l'auteur Ben, et l'archiviste Cleo (avec second facteur). Un fichier `.docx` de quelques pages téléversé par Ben (`POST /uploads` de but `import`, puis `complete`) jusqu'à l'état `clean`. Les chemins sont sous `/api/v1`, avec `X-Organization-Id`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `POST /imports` `{file_id, document:{title, description}}` | 202, `state = converting`, en-tête `Location: /api/v1/imports/{id}`. Un document « en construction » d'origine `import` apparaît dans *Mes documents*. | | |
| 2 | Relire `GET /imports/{id}` jusqu'à `awaiting_review` | `page_count` ≥ 1, `conversion_engine` renseigné, `archived_pages = 0`. | | |
| 3 | `GET /imports/{id}/pages` | Une entrée par page : titre « {titre du document} — page {n} » (`title_is_default = true`), `date_precision = undated`, `sensitivity = none`, `reviewed = false`, auteur = Ben. | | |
| 4 | `GET /imports/{id}/files/{preview_file_id}/download-url`, puis le lien reçu | 200 ; la miniature s'affiche. Le lien expire après 60 s. | | |
| 5 | Même route avec l'identifiant du fichier **original** | 404. | | |
| 6 | Rejouer l'étape 1 avec la même `Idempotency-Key` | Même réponse, même import ; un seul document et un seul import en base. | | |
| 7 | Ben : `POST /imports` `{file_id, document_id}` sur le document de l'étape 1 pendant que l'import est actif | 409 `IMPORT_IN_PROGRESS` (R13). | | |
| 8 | Ben : `POST /imports` avec un fichier encore `pending` ou infecté | 422 `FILE_NOT_CLEAN` ; aucun document créé. | | |
| 9 | Ben : `POST /imports` avec l'identifiant d'un fichier téléversé par Ada | 422 `VALIDATION_ERROR` (`file_id`). | | |
| 10 | Ben : `POST /imports` avec `document` **et** `document_id`, ou aucun des deux | 422. | | |
| 11 | Sceller un document de Ben (parcours P6), puis `POST /imports` `{file_id, document_id}` | 409 `DOCUMENT_SEALED` (INV-10). | | |
| 12 | Cleo (avec second facteur) : `GET /imports/{id}` et `/pages` | 200. Sans second facteur : 403 `MFA_REQUIRED`. | | |
| 13 | Ada (autre auteur), Dan (administrateur), puis un membre d'une autre organisation : `GET /imports/{id}`, `/pages`, une route de fichier | 404 pour tous (INV-5). | | |
| 14 | Eve (visiteur) : `POST /imports` | 403. | | |
| 15 | Journal : `IMPORT_UPLOADED` et `DOCUMENT_CREATED` (origine `import`), puis `IMPORT_CONVERTED` ; aucun titre ni description dans leurs détails | Présents, sans contenu (INV-6). | | |
| 16 | `make audit-verify` | Chaînes intactes. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
