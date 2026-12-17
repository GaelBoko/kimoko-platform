# RCT-E6-06 — Copie légère Opus d'un enregistrement archivé

| | |
|---|---|
| Tâche | E6.3b |
| Version minimale | `epic/E6-text` après fusion d'E6.3b |
| Durée | ~15 min |
| Règles vérifiées | H-20, INV-1, INV-6, ADR 0044 |

## Objectif

Vérifier qu'un enregistrement ajouté à une page archivée reçoit une copie légère Opus, sans étiquettes de l'original, et que le sceau ne bouge pas.

## Prérequis

[RCT-E6-04](RCT-E6-04-transcription-d-un-enregistrement.md) jouée ; `worker-ingest` démarré avec ffmpeg ; un enregistrement (WAV ou FLAC, d'une minute environ) avec des étiquettes (titre, artiste) ; un petit enregistrement déjà en Opus à bas débit.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Créer une page avec le grand enregistrement, l'archiver (RCT-E5-02) | Page archivée, empreinte affichée. | | |
| 2 | En SQL : `SELECT kind, engine, engine_version FROM app.block_derivative WHERE page_id = '<id>'` | Une ligne `light_copy`, moteur `ffmpeg-libopus`. | | |
| 3 | `SELECT f.bucket, f.role, f.encryption, f.scan_state, f.media_type, f.size_bytes FROM app.block_derivative d JOIN app.file_object f ON f.id = d.file_id WHERE d.page_id = '<id>'` | `derivatives`, `light_copy`, `org_dek`, `clean`, `audio/ogg`, plus petit que l'original. | | |
| 4 | Télécharger le fichier et l'ouvrir (`ffprobe`) | Opus à 48 kbps environ, mêmes canaux que l'original (mono ou stéréo). | | |
| 5 | Chercher le titre et l'artiste dans le fichier téléchargé | Aucune étiquette. | | |
| 6 | Archiver une page avec le petit enregistrement déjà léger | Aucune ligne : la copie n'aurait pas été plus légère. | | |
| 7 | Comparer `sealed_hash` et `page_seal` avant/après | Identiques. | | |
| 8 | `SELECT details FROM app.audit_log WHERE operation = 'PAGE_DERIVATIVE_RECORDED'` | Identifiants, type et moteur ; **aucun contenu**. | | |
| 9 | `make audit-verify` | Chaînes intactes. | | |

Le fichier illisible, l'objet altéré, la reprise et l'absence d'encodeur sont couverts par `tests/integration/archiving/test_derivatives_audio.py` et `tests/unit/ingestion/test_opus_derivatives.py`.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 15/12/2026 | `task/E6.3b-opus` | Claude | non jouée | Démonstrations en pause |
