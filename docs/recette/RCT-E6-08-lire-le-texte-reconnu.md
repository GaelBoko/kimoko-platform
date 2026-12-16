# RCT-E6-08 — Lire le texte reconnu et les dérivés d'une page archivée

| | |
|---|---|
| Tâche | E6.5 |
| Version minimale | `epic/E6-text` après fusion d'E6.5 |
| Durée | ~15 min |
| Règles vérifiées | INV-4, INV-5, H-02, ADR 0046 |

## Objectif

Vérifier que l'API rend, bloc par bloc, le texte reconnu courant et les dérivés d'une page archivée, par des liens de 60 s, et à qui en a le droit seulement.

## Prérequis

[RCT-E6-05](RCT-E6-05-miniatures-et-versions-legeres.md) jouée (une page archivée avec une image, un PDF et ses dérivés) ; un jeton de l'auteur ; un second compte d'une autre organisation.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET /api/v1/pages/{id}/text` en tant qu'auteur | 200 ; blocs dans l'ordre ; `text` renseigné pour le PDF, `null` pour l'image ; dérivés listés. | | |
| 2 | `GET /api/v1/pages/{id}/derived-files/{file_id}:download-url` pour une miniature | 200, `url` et `expires_at` (60 s). | | |
| 3 | Ouvrir l'`url` | L'image WebP s'affiche (déchiffrée). | | |
| 4 | Redemander un lien avec le `file_id` d'une autre page | 404. | | |
| 5 | Relancer la reconnaissance (RCT-E6-07), puis relire `/text` | Seul le texte du nouveau moteur est servi. | | |
| 6 | Appeler `/text` avec le compte de l'autre organisation | 404, aucun extrait. | | |
| 7 | Passer le document en `restricted`, appeler avec un autre auteur | 404. | | |
| 8 | Appeler `/text` sur un brouillon | 409 `PAGE_NOT_ARCHIVED`. | | |

La page retirée (404) n'est pas couverte en intégration : le passage à `withdrawn` n'existe pas encore (E12.4).

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 16/12/2026 | `task/E6.5-read-text` | Claude | non jouée | Démonstrations en pause |
