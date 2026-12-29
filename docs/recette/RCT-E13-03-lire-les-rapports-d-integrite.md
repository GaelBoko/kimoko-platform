# RCT-E13-03 — Lire les rapports d'intégrité

| | |
|---|---|
| Tâche | E13.2b |
| Version minimale | `main` après fusion d'E13.2b |
| Durée | ~15 min |
| Règles vérifiées | INV-4, INV-5, INV-9, INV-11, ADR 0092 |

## Objectif

Vérifier que l'archiviste et l'administrateur lisent les contrôles d'intégrité de leur organisation et la couverture à 30 jours par copie, sans aucun contenu, et que personne d'autre n'y accède.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Au moins un contrôle enregistré (RCT-E13-02, ou `kimoko storage fixity-sweep --org <slug> --all`).
- Chloé est `org_admin`, Ben est auteur, une autre organisation a son administrateur.
- `TOKEN_CHLOE`, `TOKEN_BEN` : jetons de développement ; `ORG` : identifiant de l'organisation de Chloé.

## Données

Fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET /api/v1/admin/fixity-reports` (Chloé, `X-Organization-Id: ORG`) | `200`, `items` du plus récent au plus ancien (`id`, `file_object_id`, `copy_location`, `checked_at`, `outcome`), `coverage` avec `window_days` 30 et la copie `primary`. | | |
| 2 | Même appel avec un archiviste | `200`, même contenu. | | |
| 3 | Même appel avec Ben (auteur) | `403 FORBIDDEN_ACTION`. | | |
| 4 | `?outcome=mismatch`, puis `?outcome=ok`, puis `?outcome=autre` | Seuls les contrôles du résultat demandé ; `422` pour une valeur inconnue. | | |
| 5 | `?from=<date récente>` | Aucun contrôle plus ancien que la date. | | |
| 6 | `?limit=1`, puis `?limit=1&cursor=<next_cursor>` | Page suivante sans doublon ; `next_cursor` nul à la fin. Le même curseur avec un autre `outcome` : `400 INVALID_CURSOR`. | | |
| 7 | Administrateur de l'autre organisation | Ses propres contrôles seulement (vide si aucun). Chloé avec l'`X-Organization-Id` de l'autre organisation : `404`. | | |
| 8 | Chercher dans la réponse une clé d'objet, une empreinte ou un texte de page | Rien : seuls des identifiants, la copie, la date et le résultat. | | |

## Remise en état

Aucune : la lecture ne change rien.
