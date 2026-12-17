# RCT-E6-07 — Relancer la reconnaissance du texte

| | |
|---|---|
| Tâche | E6.4 |
| Version minimale | `epic/E6-text` après fusion d'E6.4 |
| Durée | ~15 min |
| Règles vérifiées | H-20, INV-1, INV-5, INV-6, ADR 0045 |

## Objectif

Vérifier qu'après un changement de moteur, la commande `kimoko ingestion rerun` relit les pages archivées, ajoute un texte courant sans effacer l'ancien, et que le sceau ne bouge pas.

## Prérequis

[RCT-E6-03](RCT-E6-03-ocr-d-une-image-et-d-un-scan.md) jouée (une page scannée archivée et reconnue) ; `worker-ingest` démarré ; une manière de changer la version d'un moteur (mise à jour de Tesseract, ou `WHISPER_MODEL` différent pour un enregistrement).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Noter `sealed_hash` de la page et les objets du bucket `archive` | Valeurs de référence. | | |
| 2 | `kimoko ingestion rerun --org <slug> --dry-run` | Journal technique : `recognition_requested`, nombre de pages archivées, aucune écriture. | | |
| 3 | `SELECT count(*) FROM app.outbox_event WHERE event_type = 'PageRecognitionRequested'` | 0. | | |
| 4 | Sans changer de moteur : `kimoko ingestion rerun --org <slug> --page <id>` | Un événement ; après le passage du worker, **aucun** nouveau `page_text`. | | |
| 5 | Changer le moteur, puis `kimoko ingestion rerun --org <slug> --document <id>` | Un événement par page archivée du document ; les brouillons sont absents. | | |
| 6 | `SELECT engine, engine_version, is_current FROM app.page_text WHERE page_id = '<id>' ORDER BY created_at` | L'ancien texte `is_current = false`, le nouveau `true`. | | |
| 7 | Comparer `sealed_hash` et les objets du bucket `archive` | Identiques à l'étape 1. | | |
| 8 | `SELECT details FROM app.audit_log WHERE operation = 'PAGE_RECOGNITION_REQUESTED'` | Identifiant de la page, acteur `system:recognition-cli` ; **aucun texte**. | | |
| 9 | `kimoko ingestion rerun --org inconnue` | Erreur de configuration (code 2), rien en file. | | |
| 10 | `make audit-verify` | Chaînes intactes. | | |

La sélection (brouillon, autre organisation, `--limit`, lots) et l'idempotence sont couvertes par `tests/integration/archiving/test_rerun_recognition.py`.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 16/12/2026 | `task/E6.4-rerun-ocr` | Claude | non jouée | Démonstrations en pause |
