# RCT-E10-02 — Autoriser une publication et lire les contrôles

| | |
|---|---|
| Tâche | E10.3a, E10.3b, E10.3c2 |
| Version minimale | `main` après fusion d'E10.3c2 |
| Durée | ~25 min |
| Règles vérifiées | R14, DOM-07, API-04, INV-3, INV-5, INV-6, INV-11, DB-17 |

## Objectif

Vérifier, par l'API, qu'une demande soumise s'autorise avec la déclaration en vigueur, que les contrôles tournent ensuite, que leurs résultats se lisent sans aucun extrait de contenu, et qu'une demande n'est prête que si toutes les règles bloquantes sont `passed` (jamais sur un `skipped`, `uncertain` ou `error`). Vérifier aussi qui peut autoriser.

## Prérequis

- `make dev` et `make seed` ; un worker `default` qui tourne.
- Jetons : Ben (auteur), Ada (autre auteur), Cleo (archiviste, second facteur), Dan (administrateur, avec et sans second facteur).
- Un document « Mouyondzi » de Ben, une page archivée dont un bloc contient `canarie10`, une demande **soumise** avec une licence.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `POST …/authorize` sans `Idempotency-Key` | 428 `IDEMPOTENCY_KEY_REQUIRED`. | | |
| 2 | Ben : avec `declaration_accepted: false`, puis `declaration_version: "2020-01"` | 422 `DECLARATION_REQUIRED` les deux fois ; la demande reste `awaiting_authorization`. | | |
| 3 | Une demande soumise **sans licence** : `authorize` | 422 `RIGHTS_REQUIRED`. | | |
| 4 | Ada, un auteur d'une autre organisation, Cleo (document non institutionnel) : `authorize`, `GET`, `recheck` | 404 à chaque fois (INV-5). | | |
| 5 | Dan sans second facteur : `authorize` | 403 `MFA_REQUIRED`. Avec le second facteur : `GET` 200, `can.authorize` vrai. | | |
| 6 | Ben : `POST …/authorize` (`declaration_version: "2026-11"`, `declaration_accepted: true`) | 202, `state = checking`, `check_run_id`, en-tête `Location`. Rejouer avec la même clé : la même réponse. | | |
| 7 | `GET` aussitôt, puis après quelques secondes | D'abord `last_check_run.finished_at` nul ; ensuite `state = ready`, `ready = true` (page de texte seul : le PDF/A est le seul fichier, sans contenu actif ni métadonnée cachée). | | |
| 8 | Lire `last_check_run.results` | Une ligne par règle active : `integrity.archived`, `scope.exact`, `identification.org_rights`, `consent.required`, `consent.sacred` à `passed` ; `sources.unsourced` à `passed` avec le nombre de blocs sans source ; `security.antivirus`, `privacy.pii`, `quality.legibility`, `integrity.hash`, `security.formats` et `hidden_metadata.strip` à `passed` ; `privacy.signatures` (avertissement) à `skipped` (`PHASE_2`). Aucune ligne `consent.living_person_sheet`. Aucun texte de bloc. | | |
| 9 | Ben : `authorize` de nouveau | 409 `PUBLICATION_INVALID_TRANSITION`. | | |
| 10 | Ben : `POST …/recheck` | 202, nouveau `check_run_id`, `state = checking`, puis de nouveau `ready` ; la première campagne est conservée en base. | | |
| 10b | Dans une page, ajouter un bloc image JPEG avec EXIF (auteur, GPS), l'archiver, l'ajouter à une nouvelle demande, autoriser | `hidden_metadata.strip` à `uncertain` (`kinds` : `exif`, `gps`…, `count`, aucune valeur) ; `state = needs_correction`, `ready = false`. | | |
| 10c | Altérer l'objet du PDF/A de la page dans MinIO, puis `recheck` | `integrity.hash` à `failed` (`MISMATCH`), cible le fichier ; `state = needs_correction`. | | |
| 11 | Journal d'audit | `PUBLICATION_AUTHORIZED` puis `PUBLICATION_CHECKED` (compteurs seulement) ; aucune trace de `canarie10`. | | |
| 12 | Outbox (E11.3b1) : `SELECT event_type, payload FROM app.outbox_event WHERE aggregate_id = '<id de la demande>' ORDER BY occurred_at` | Après l'étape 7 : `PublicationAuthorized` puis une ligne `PublicationReady` dont `payload` ne contient que `request_id`, `document_id` et le `run_id` de la campagne ; après l'étape 10, une seconde `PublicationReady` avec le nouveau `run_id`. Aucune `PublicationReady` pour les demandes des étapes 10b et 10c (`needs_correction`). | | |

Aucune écriture de `fixity_check` ni d'entrée `FIXITY_CHECKED` par les contrôles : ils relisent sans enregistrer.

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 22/12/2026 | task/E10.3b-publication-authorize | non jouée | Couverte par `test_publication_authorize_api.py` et `test_publication_check_campaign.py`. Une publication `ready` attend les règles à outils (E10.3c). |
| 22/12/2026 | task/E10.3c2-publication-file-checks | non jouée | Couverte par `test_file_rules.py`, `test_inspection.py`, `test_examine_page.py` (MinIO réel) et le PDF/A réel (`test_rendition.py`). Les étapes 10b et 10c ne sont jouées qu'à la main. |
| 23/12/2026 | task/E11.3b1-publication-ready | non jouée | Étape 12 ajoutée : l'événement `PublicationReady` (ADR 0072). |
