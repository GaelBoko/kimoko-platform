# RCT-E5-08 — Vérifier le sceau d'une page archivée

| | |
|---|---|
| Tâche | E5.8 |
| Version minimale | `epic/E5-archiving` après fusion d'E5.8 ; images `api` et `worker-default` reconstruites |
| Durée | ~10 min |
| Règles vérifiées | INV-1, INV-4, INV-6, ADR 0039 |

## Objectif

Lire le sceau d'une page archivée, demander la vérification de ses empreintes et lire le résultat.

## Prérequis

[RCT-E5-02](RCT-E5-02-archiver-une-page.md) jouée : `API`, `ORG`, `TOKEN_A` (auteur), une page archivée `PAGE`, une page en construction `DRAFT`, et `TOKEN_C` (membre d'une autre organisation).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET $API/pages/$PAGE/seal` avec `TOKEN_A` | `200` ; `sealed_hash` identique à celui de l'archivage, `manifest` présent, `integrity.outcome: never_checked`. | | |
| 2 | `POST $API/pages/$PAGE/seal:verify` avec `TOKEN_A` | `202` ; `requested_at`, en-tête `Location` vers `.../seal`. | | |
| 3 | Après quelques secondes, refaire l'étape 1 | `integrity.outcome: ok`, `checked_at` postérieur à `requested_at`. | | |
| 4 | `POST` puis `GET` sur `DRAFT` avec `TOKEN_A` | `409 PAGE_NOT_ARCHIVED`. | | |
| 5 | `GET $API/pages/$PAGE/seal` avec `TOKEN_C` et son organisation | `404`. | | |
| 6 | Journal de l'organisation, puis `make audit-verify` | Une entrée `FIXITY_CHECKED` par fichier de la page, sans titre ni texte ; chaîne intacte. | | |

La détection d'un objet altéré ou d'un texte modifié en base ne se joue pas à la main ; elle est couverte par `tests/integration/archiving/test_seal_verify_api.py`.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 11/12/2026 | `task/E5.8-seal-verify` | Claude | non jouée | Démonstrations en pause |
