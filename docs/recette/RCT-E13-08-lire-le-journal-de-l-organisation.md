# RCT-E13-08 — Lire le journal de l'organisation

| | |
|---|---|
| Tâche | E13.1a |
| Version minimale | `main` après fusion d'E13.1a |
| Durée | ~15 min |
| Règles vérifiées | INV-4, INV-5, INV-6, SEC-01, ADR 0099, parcours P12 |

## Objectif

Vérifier que l'administrateur lit et filtre le journal de son organisation, sans contenu ni donnée personnelle, et que seuls l'administrateur et l'archiviste (avec second facteur) y accèdent.

## Prérequis

- `make dev`, `make migrate` et `make seed`.
- Quelques opérations déjà faites : un document créé, une page archivée.
- Chloé est `org_admin`, Ben est auteur, un membre est archiviste ; une autre organisation a son administrateur.
- Jetons de développement de chacun (second facteur pour Chloé et l'archiviste) ; `ORG` : identifiant de l'organisation de Chloé.

## Données

Fictives. Donner au document un titre reconnaissable, par exemple « Titre témoin 4471 ».

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `GET /api/v1/audit` (Chloé, `X-Organization-Id: ORG`) | `200`, entrées par `seq` décroissant, `next_cursor`, aucun total. | | |
| 2 | Chercher dans la réponse « Titre témoin 4471 », un texte de page, un nom ou une adresse e-mail | Rien : identifiants, codes, états, dates et rôles seulement. | | |
| 3 | `?object_type=page`, `?object_id=<page>`, `?operation=PAGE_ARCHIVED`, `?actor_id=<Ben>` | Seules les entrées demandées. | | |
| 4 | `?from=<date>&to=<date>` avec fuseau, puis sans fuseau | Entrées de la période (`from` inclus, `to` exclu) ; `422 VALIDATION_ERROR` sans fuseau. | | |
| 5 | `?limit=1`, puis `?limit=1&cursor=<next_cursor>` | Entrée suivante, sans doublon. Le même curseur avec un autre filtre : `400 INVALID_CURSOR`. | | |
| 6 | Même appel avec Ben | `403 FORBIDDEN_ACTION`. | | |
| 6b | Même appel avec l'archiviste, avec puis sans second facteur | `200` avec ; `403 MFA_REQUIRED` sans (matrice suivie, ADR 0099). | | |
| 7 | Chloé sans second facteur | `403 MFA_REQUIRED`. | | |
| 8 | Chloé avec l'`X-Organization-Id` de l'autre organisation | `404`. | | |
| 9 | Administrateur de l'autre organisation, sur la sienne | Ses entrées seulement, aucune de `ORG`. | | |

## Remise en état

Aucune : la lecture ne change rien et n'est pas journalisée.
