# RCT-E6-01 — Texte reconnu d'une page archivée (texte natif)

| | |
|---|---|
| Tâche | E6.1a |
| Version minimale | `epic/E6-text` après fusion d'E6.1a |
| Durée | ~15 min |
| Règles vérifiées | H-20, INV-1, INV-6, DB-14 |

## Objectif

Vérifier qu'une page archivée reçoit le texte de ses blocs de texte dans `page_text`, que la page, son sceau et l'archive ne bougent pas, et que ni le journal ni les événements ne contiennent ce texte.

## Prérequis

[RCT-E5-02](RCT-E5-02-archiver-une-page.md) jouée, `make dev` démarré, `worker-ingest` actif (file `ingest`).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `make migrate` | Migration `e6_2_private_page_text` appliquée. | | |
| 2 | Créer une page avec un bloc de texte « Le marché de Brazzaville », l'archiver (RCT-E5-02) | La page est archivée, avec son empreinte. | | |
| 3 | Attendre quelques secondes, puis en SQL (propriétaire) : `SELECT engine, engine_version, is_current, plain_text, quality_score FROM app.page_text WHERE page_id = '<id>'` | Une ligne : `native-text`, `1`, `true`, le texte, `1`. | | |
| 4 | Comparer `page.sealed_hash` et `page_seal.manifest_sha256` avec ceux de l'étape 2 | Identiques. | | |
| 5 | `SELECT operation, details FROM app.audit_log WHERE operation = 'PAGE_TEXT_RECORDED'` | Une entrée : identifiants de la page et du bloc, moteur ; **aucun texte**. | | |
| 6 | `SELECT payload FROM app.outbox_event WHERE event_type = 'PageTextUpdated'` | Identifiants et moteur ; **aucun texte**. | | |
| 7 | Archiver une page qui ne contient qu'une image | Aucune ligne `page_text` pour cette page. | | |
| 8 | `make audit-verify` | Chaînes intactes. | | |

La relance d'un moteur (nouvelle version) est couverte par `tests/integration/archiving/test_recognize_page.py` ; la commande d'administration arrive avec E6.4.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 13/12/2026 | `task/E6.1a-recognize-native-text` | Claude | non jouée | Démonstrations en pause |
