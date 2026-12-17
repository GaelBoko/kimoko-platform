# RCT-E6-02 — Texte d'un PDF d'une page archivée

| | |
|---|---|
| Tâche | E6.1b |
| Version minimale | `epic/E6-text` après fusion d'E6.1b |
| Durée | ~20 min |
| Règles vérifiées | H-20, INV-1, INV-6, ADR 0040 |

## Objectif

Vérifier que la couche texte d'un PDF ajouté à une page archivée est enregistrée, qu'un PDF sans texte n'en produit pas, et que le sceau ne bouge pas.

## Prérequis

[RCT-E6-01](RCT-E6-01-texte-natif-d-une-page.md) jouée ; `worker-ingest` reconstruit (l'image contient `pypdf`) ; deux PDF : un avec du texte sélectionnable (exporté d'un traitement de texte), un scan sans couche texte.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Créer une page avec le PDF à texte, l'archiver (RCT-E5-02) | Page archivée, empreinte affichée. | | |
| 2 | En SQL : `SELECT engine, engine_version, quality_score, left(plain_text, 80) FROM app.page_text WHERE page_id = '<id>'` | Une ligne `pdf-text-layer`, version `pypdf-…/1`, qualité vide, début du texte du PDF. | | |
| 3 | Archiver une page avec le PDF scanné | Page archivée. | | |
| 4 | Même requête pour cette page | Aucune ligne `pdf-text-layer`. | | |
| 5 | Comparer `sealed_hash` et `page_seal` avant/après la reconnaissance | Identiques. | | |
| 6 | `SELECT details FROM app.audit_log WHERE operation = 'PAGE_TEXT_RECORDED'` | Identifiants et moteur ; **aucun texte**. | | |
| 7 | `make audit-verify` | Chaînes intactes. | | |

L'objet altéré, le service de clés injoignable et le PDF protégé par mot de passe sont couverts par `tests/integration/archiving/test_recognize_pdf.py`.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 13/12/2026 | `task/E6.1b-pdf-text` | Claude | non jouée | Démonstrations en pause |
