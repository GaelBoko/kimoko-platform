# RCT-E6-04 — Transcription d'un enregistrement audio

| | |
|---|---|
| Tâche | E6.1d |
| Version minimale | `epic/E6-text` après fusion d'E6.1d |
| Durée | ~30 min |
| Règles vérifiées | H-20, INV-1, INV-6, ADR 0042 |

## Objectif

Vérifier qu'un enregistrement audio ajouté à une page archivée est transcrit par faster-whisper, que le texte et l'horodatage des mots sont enregistrés, et que le sceau ne bouge pas.

## Prérequis

[RCT-E6-03](RCT-E6-03-ocr-d-une-image-et-d-un-scan.md) jouée ; `worker-ingest` **reconstruit** (`make images` : ffmpeg, faster-whisper et le modèle `small`) ; un enregistrement de quelques secondes en français, net (OGG, MP3 ou WAV), et un fichier audio de bruit ou de silence.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Créer une page avec l'enregistrement, l'archiver (RCT-E5-02) | Page archivée, empreinte affichée. | | |
| 2 | En SQL : `SELECT engine, engine_version, quality_score, layout_file_id, plain_text FROM app.page_text WHERE page_id = '<id>'` | Une ligne `faster-whisper-small`, version `<version>/1`, qualité entre 0 et 1, un `layout_file_id`, le texte prononcé (à la ponctuation près). | | |
| 3 | `SELECT bucket, role, encryption, scan_state, media_type FROM app.file_object WHERE id = '<layout_file_id>'` | `derivatives`, `word_positions`, `org_dek`, `clean`, `application/json`. | | |
| 4 | Télécharger ce fichier par l'API de téléchargement et l'ouvrir | `unit: "second"`, une liste de mots avec début et fin croissants, la langue `fr`. | | |
| 5 | Archiver une page avec le fichier de silence | Page archivée, **aucune** ligne `page_text` pour ce bloc, aucune erreur dans le journal du worker. | | |
| 6 | Comparer `sealed_hash` et `page_seal` avant/après la transcription | Identiques. | | |
| 7 | `SELECT details FROM app.audit_log WHERE operation = 'PAGE_TEXT_RECORDED'` | Identifiants et moteur ; **aucun texte**. | | |
| 8 | Chercher le texte dans le bucket `derivatives` (MinIO) | Introuvable en clair : le fichier est chiffré. | | |
| 9 | `make audit-verify` | Chaînes intactes. | | |

Le fichier illisible, le délai dépassé, la reprise et le plafond d'une heure sont couverts par `tests/integration/archiving/test_recognize_audio.py` et `tests/unit/ingestion` ; la lecture par le vrai modèle par un test `-m slow` dans l'image ingest.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 13/12/2026 | `task/E6.1d-whisper` | Claude | non jouée | Démonstrations en pause |
