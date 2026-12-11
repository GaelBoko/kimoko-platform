# RCT-E5-01 — Aperçu d'archivage d'une page et jeton (P3)

| | |
|---|---|
| Tâche | E5.3 |
| Version minimale | `epic/E5-archiving` après fusion d'E5.3 ; image `api` reconstruite (WeasyPrint, veraPDF) |
| Durée | ~20 min |
| Règles vérifiées | R5, INV-4, INV-11, ADR 0029, 0031 |

## Objectif

Obtenir les huit contrôles, l'aperçu PDF/A et le jeton d'archivage d'un brouillon, sans rien écrire dans l'archive.

## Prérequis

[RCT-E4-02](RCT-E4-02-ajouter-des-pages.md) jouée : `API`, `ORG`, `TOKEN_A` (auteur), `TOKEN_B` (autre membre), un document `DOC` de A. Créer une page `PAGE` avec un titre, `author_label`, `unsourced_accepted: true` et un bloc de texte.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `POST $API/pages/$PAGE/archive:preview` avec `TOKEN_A` | `200` ; huit contrôles `passed`, `can_archive: true`, `archive_token` présent, `preview.page_count` ≥ 1. | | |
| 2 | Ouvrir `preview.pdf_url` (relatif à `$API`) dans les 10 minutes | Le PDF s'affiche, avec titre, date, auteur et texte ; ni numéro ni date d'archivage. | | |
| 3 | Rejouer l'étape 1 | Nouveau jeton ; `draft_hash` identique (décoder le jeton : seconde partie, base64). | | |
| 4 | Modifier le titre de la page, rejouer l'étape 1 | Le `draft_hash` du jeton change. | | |
| 5 | Retirer l'auteur affiché (`author_label: null`), rejouer | `author_present` = `failed` avec un message en français ; `can_archive: false`, `archive_token: null`, aperçu tout de même fourni. | | |
| 6 | Vider la page de ses blocs, rejouer | `at_least_one_block` = `failed`, `pdfa_valid` = `skipped`, pas d'aperçu. | | |
| 7 | Aperçu avec `TOKEN_B` | `404`. | | |
| 8 | `GET $API/pages/$PAGE` | La page est toujours `draft`, sans numéro. | | |
| 9 | Premier aperçu après redémarrage de l'API | Dans les 10 s (le pool de rendu est préchauffé au démarrage). | | |

Le jeton n'est utilisable qu'à partir d'E5.4 (`POST /pages/{id}/archive`).

## Remise en état

Les aperçus non confirmés laissent des fichiers chiffrés dans `working` ; ils seront balayés en E5.7. `make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 09/12/2026 | `task/E5.3-archive-preview` | Claude | non jouée | Démonstrations en pause ; couvert par `tests/integration/archiving/test_archive_preview_api.py` |
