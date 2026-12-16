# RCT-E6-05 — Miniatures et versions légères d'une page archivée

| | |
|---|---|
| Tâche | E6.3a |
| Version minimale | `epic/E6-text` après fusion d'E6.3a |
| Durée | ~20 min |
| Règles vérifiées | H-20, INV-1, INV-6, ADR 0043 |

## Objectif

Vérifier qu'une photo et un PDF ajoutés à une page archivée reçoivent une miniature (et une version légère pour une grande photo), sans métadonnées de l'original, et que le sceau ne bouge pas.

## Prérequis

[RCT-E6-03](RCT-E6-03-ocr-d-une-image-et-d-un-scan.md) jouée ; `worker-ingest` démarré ; une photo JPEG de plus de 2000 px avec des métadonnées EXIF (description, lieu), une petite image (moins de 1000 px), un PDF de deux pages.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Créer une page avec la grande photo, l'archiver (RCT-E5-02) | Page archivée, empreinte affichée. | | |
| 2 | En SQL : `SELECT kind, engine, engine_version, source_sha256 FROM app.block_derivative WHERE page_id = '<id>' ORDER BY kind` | Deux lignes : `light_copy` et `thumbnail`, moteur `pillow`. | | |
| 3 | `SELECT f.bucket, f.role, f.encryption, f.scan_state, f.media_type FROM app.block_derivative d JOIN app.file_object f ON f.id = d.file_id WHERE d.page_id = '<id>'` | `derivatives`, rôle du type, `org_dek`, `clean`, `image/webp`. | | |
| 4 | Télécharger les deux fichiers (API de téléchargement) et les ouvrir | WebP de 320 px et de 1600 px sur le grand côté, image à l'endroit. | | |
| 5 | Chercher la description EXIF et le lieu de la photo dans les fichiers téléchargés (`exiftool`) | Aucune métadonnée. | | |
| 6 | Archiver une page avec la petite image | Une miniature seulement, pas de version légère. | | |
| 7 | Archiver une page avec le PDF | Une miniature, moteur `pypdfium2`, de la première page. | | |
| 8 | Comparer `sealed_hash` et `page_seal` avant/après | Identiques. | | |
| 9 | `SELECT details FROM app.audit_log WHERE operation = 'PAGE_DERIVATIVE_RECORDED'` | Identifiants, type et moteur ; **aucun contenu**. | | |
| 10 | Chercher le contenu du WebP dans le bucket `derivatives` (MinIO) | Illisible en clair : fichier chiffré. | | |
| 11 | `make audit-verify` | Chaînes intactes. | | |

L'image illisible, trop grande ou trop lente, l'objet altéré et la reprise sont couverts par `tests/integration/archiving/test_derivatives.py` et `tests/unit/ingestion/test_derivatives.py`.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 15/12/2026 | `task/E6.3a-derivatives` | Claude | non jouée | Démonstrations en pause |
