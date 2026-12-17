# RCT-E7-04 — Conversion d'un import et garde contre les macros

| | |
|---|---|
| Tâche | E7.2c |
| Version minimale | `main` après fusion d'E7.2c |
| Durée | ~25 min |
| Règles vérifiées | R11, INV-1, INV-6, INV-11, SEC-07, SEC-09, ADR 0049 |

## Objectif

Vérifier qu'un import converti donne des aperçus par page chiffrés et lisibles, qu'un fichier qui ne se convertit pas fait échouer l'import avec un code sans contenu, qu'un fichier bureautique avec macro n'atteint jamais LibreOffice, et que le journal ne contient aucun contenu. Il n'y a pas encore d'écran ni d'endpoint d'import (E7.3, E7.4) : la recette passe par les tests et la base.

## Prérequis

Docker démarré (Testcontainers). Image `kimoko-backend-ingest` construite pour l'étape 5.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `cd backend && uv run pytest tests/unit/ingestion/test_macros.py -q` | 30 verts : lieux des macros (OOXML, ODF, fichier composé), texte « Macros » non refusé, évènements, fichier non bureautique `unreadable`. | | |
| 2 | `uv run pytest tests/integration/archiving/test_import_conversion.py -q` | 14 verts : PDF, image, ZIP en ordre naturel, bureautique (convertisseur factice), macro refusée sans appel au convertisseur, PDF protégé, ZIP piégé, original absent, type refusé, limite de pages de l'organisation, rejeu sans doublon, résultat ignoré hors `converting`, journal sans contenu. | | |
| 3 | Dans le test du PDF : relire une ligne `import_page_preview` et le fichier de sa page | Page PDF lisible, miniature WebP, fichiers `org_dek`, `clean`, dans `working` et `derivatives`. | | |
| 4 | Dans un test d'échec : lire `imported_file` | `state = failed`, `error_code` = code stable (`encrypted`, `zip_unsupported_entry`, `macros_present`…), aucun fichier stocké. | | |
| 5 | Lancer `tests/unit/ingestion/test_libreoffice_real.py` dans l'image (voir RCT-E7-03) | Toujours vert. | | |
| 6 | `uv run pytest tests/security tests/invariants -q` | Aucun test de sécurité ni d'invariant modifié, tous verts. | | |

**Limite connue** : la garde ne voit pas une macro Excel 4 dans un `.xls` ancien (ADR 0049) ; le blocage des macros par le profil LibreOffice reste non démontré.

## Remise en état

Aucune.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
