# RCT-E6-03 — OCR d'une image et d'un PDF scanné

| | |
|---|---|
| Tâche | E6.1c |
| Version minimale | `epic/E6-text` après fusion d'E6.1c |
| Durée | ~30 min |
| Règles vérifiées | H-20, INV-1, INV-6, ADR 0041 |

## Objectif

Vérifier qu'une image et un PDF scanné ajoutés à une page archivée sont lus par Tesseract, que le texte et les positions des mots sont enregistrés, et que le sceau ne bouge pas.

## Prérequis

[RCT-E6-02](RCT-E6-02-texte-d-un-pdf.md) jouée ; `worker-ingest` **reconstruit** (`make images` : l'image contient Tesseract et la langue française) ; une photo ou un scan de texte français lisible (PNG ou JPEG), un PDF scanné de deux pages (sans couche texte), un PDF avec texte sélectionnable.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Créer une page avec l'image, l'archiver (RCT-E5-02) | Page archivée, empreinte affichée. | | |
| 2 | En SQL : `SELECT engine, engine_version, quality_score, layout_file_id, left(plain_text, 80) FROM app.page_text WHERE page_id = '<id>'` | Une ligne `tesseract:fra`, version `5.3.0/1` (ou celle de l'image), qualité entre 0 et 1, un `layout_file_id`, début du texte de l'image. | | |
| 3 | `SELECT bucket, role, encryption, scan_state, media_type FROM app.file_object WHERE id = '<layout_file_id>'` | `derivatives`, `word_positions`, `org_dek`, `clean`, `application/json`. | | |
| 4 | Archiver une page avec le PDF scanné de deux pages | Page archivée. | | |
| 5 | Même requête pour cette page | Une ligne `tesseract:fra` dont le texte contient les deux pages, séparées par une ligne vide. | | |
| 6 | Archiver une page avec le PDF à texte sélectionnable | Une ligne `pdf-text-layer` seulement, **aucune** ligne `tesseract:fra`. | | |
| 7 | Comparer `sealed_hash` et `page_seal` avant/après la reconnaissance | Identiques. | | |
| 8 | `SELECT details FROM app.audit_log WHERE operation = 'PAGE_TEXT_RECORDED'` | Identifiants et moteur ; **aucun texte**. | | |
| 9 | Chercher le texte reconnu dans le bucket `derivatives` (MinIO) | Introuvable en clair : le fichier de positions est chiffré. | | |
| 10 | `make audit-verify` | Chaînes intactes. | | |

L'image trop grande, illisible ou trop lente, le PDF de plus de 50 pages, l'objet altéré et la reprise sont couverts par `tests/integration/archiving/test_recognize_ocr.py` ; la lecture par le vrai Tesseract par `tests/unit/ingestion/test_tesseract_ocr.py` (`-m slow`, dans l'image ingest).

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 13/12/2026 | `task/E6.1c-ocr` | Claude | non jouée | Démonstrations en pause |
