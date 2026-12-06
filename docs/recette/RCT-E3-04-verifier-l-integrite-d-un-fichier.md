# RCT-E3-04 — Vérifier l'intégrité d'un fichier stocké

| | |
|---|---|
| Tâche | E3.6 |
| Version minimale | `epic/E3-storage` après fusion d'E3.6 ; migration `e3_6_private_fixity_check` appliquée (`make migrate`, image `migrate` reconstruite) |
| Durée | ~15 min |
| Règles vérifiées | DB-06, INV-6 (journal), SECURITY_MODEL §9.4 (empreinte sur le clair) |

## Objectif

Contrôler un fichier chiffré : intact, puis altéré, puis supprimé ; constater l'enregistrement, le journal et le code de sortie.

## Prérequis

[RCT-E3-02](RCT-E3-02-verifier-un-televersement.md) jouée : un fichier `clean` (`FILE_ID` = `file_id` de `GET /uploads/{id}`), `ORG_SLUG` ; accès à la console MinIO.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `docker compose … run --rm worker-ingest kimoko storage verify-file --org $ORG_SLUG --file-id $FILE_ID` | Journal `fixity_checked outcome=ok` ; code de sortie 0. | | |
| 2 | Console MinIO, bucket `working` : télécharger l'objet `<ORG>/block_file/<sha>.png`, modifier un octet, le renvoyer (écraser) | Objet remplacé. | | |
| 3 | Rejouer l'étape 1 | `fixity_failed outcome=unreadable` ; code 1. | | |
| 4 | Supprimer l'objet dans MinIO, rejouer | `outcome=missing` ; code 1. | | |
| 5 | `psql` : `SELECT outcome, checked_at FROM app.fixity_check ORDER BY checked_at` (organisation active) | Trois lignes : `ok`, `unreadable`, `missing` ; aucun `UPDATE` ni `DELETE` possible (`append_only`). | | |
| 6 | `kimoko audit verify --org $ORG_SLUG` | Chaîne valide ; entrées `FIXITY_CHECKED` puis `FIXITY_FAILED`, sans contenu. | | |

## Remise en état

Supprimer le fichier d'essai ou ne plus l'utiliser (l'objet est irrécupérable après l'étape 4).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 06/12/2026 | `task/E3.6-fixity-check` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/storage/test_fixity.py` |
