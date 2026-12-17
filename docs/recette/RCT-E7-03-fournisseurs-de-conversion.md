# RCT-E7-03 — Fournisseurs de conversion d'un import

| | |
|---|---|
| Tâche | E7.2b |
| Version minimale | `main` après fusion d'E7.2b |
| Durée | ~15 min |
| Règles vérifiées | SEC-07, SEC-09, H-38, ADR 0048 |

## Objectif

Vérifier que les règles et fournisseurs de conversion refusent ce qu'ils doivent refuser, sans contenu documentaire dans les erreurs, et qu'un document bureautique devient des pages PDF dans l'image `worker-ingest`. Rien n'est encore visible dans l'application : la tâche `ingestion.convert_import` arrive en E7.2c.

## Prérequis

Image `kimoko-backend-ingest` construite (voir RCT-E7-02). Docker démarré.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `cd backend && uv run pytest tests/unit/ingestion/test_conversion.py -q` | Règles pures vertes : plan par type, limites H-38 (valeurs mal formées → défaut), ZIP SEC-09 (1 001 entrées, ratio > 100, archive imbriquée, `..`, chemin absolu, lien symbolique, fichier non image), ordre naturel (`p2` avant `p10`). | | |
| 2 | `uv run pytest tests/unit/ingestion/test_conversion_providers.py -q` | Verts : PDF découpé page par page, PDF protégé refusé, TIFF multi-pages refusé, ZIP piégé refusé, travail tué au délai, lancement de LibreOffice (HOME, profil copié, environnement minimal, dossier effacé). | | |
| 3 | Lancer `tests/unit/ingestion/test_libreoffice_real.py` dans l'image (`--network none --read-only`, utilisateur de l'image, sources montées en lecture seule) | 1 test vert : un `.odt` de 3 pages donne 3 pages PDF, une miniature WebP, « Élise » lisible. | | |
| 4 | Lire la version : `LibreOfficeConverter().version()` dans l'image | `7.4.7.2`. | | |
| 5 | `uv run pytest tests/security -q` | Aucun test de sécurité modifié ni affaibli. | | |

**Limite connue** : le blocage des macros n'est pas démontré (ADR 0048, « Limite constatée ») ; une option de refus avant conversion est proposée, non réalisée.

## Remise en état

Aucune.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
