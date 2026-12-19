# RCT-E8-04 — Lire un document dans le temps

| | |
|---|---|
| Tâche | E8.3 |
| Version minimale | `main` après fusion d'E8.3 |
| Durée | ~20 min |
| Règles vérifiées | R1, H-02, H-21, INV-4, INV-5, INV-9 |

## Objectif

Vérifier, par l'API, que la vue chronologique d'un document ne montre que ses pages archivées. Les pages datées doivent venir d'abord, par date de début puis par numéro, et les pages non datées ensuite, par numéro. Un intervalle `from`/`to` doit garder les pages dont la période le chevauche, et la pagination doit traverser les deux groupes sans perte ni doublon.

## Prérequis

- `make dev` et `make seed`.
- Jetons : Ben (auteur), Ada (autre auteur de la même organisation) et un membre d'une autre organisation.
- Un document de Ben (visibilité `org`) avec six pages archivées, dans cet ordre d'archivage :
  1. le 2 mai 1960 (jour) ;
  2. l'année 1959 (du 1er janvier au 31 décembre 1959) ;
  3. non datée ;
  4. le 1er janvier 1959 (jour) ;
  5. non datée ;
  6. mars 1958 (mois, du 1er au 31 mars).
- Un brouillon daté du 1er juin 1957, titré « Brouillon témoin ».
- Un second document de Ben en visibilité `restricted`, avec une page archivée.
- Les chemins sont sous `/api/v1`, avec l'en-tête `X-Organization-Id`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `GET /documents/{id}/timeline` | 200 : numéros dans l'ordre 6, 2, 4, 1, 3, 5. `next_cursor = null`. Le brouillon n'apparaît pas, même pour son auteur. | | |
| 2 | Ada : même requête | Même ordre, sans le brouillon (H-21). | | |
| 3 | Ben : `?from=1959-06-01` | 2 et 1 : l'année 1959 court encore, la note du 1er janvier non. Aucune page non datée. | | |
| 4 | Ben : `?to=1959-01-01` | 6, 2, 4. | | |
| 5 | Ben : `?from=1959-06-01&to=1959-06-30`, puis `?from=1960-05-02&to=1960-05-02` | 2, puis 1. | | |
| 6 | Ben : `?from=1960-01-01&to=1959-12-31` | 422 `VALIDATION_ERROR` sur `from`. `?from=1959-13-01` : 422 aussi. | | |
| 7 | Ben : `?limit=4`, puis la page suivante avec `cursor` | 6, 2, 4, 1, puis 3, 5 avec `next_cursor = null`. Refaire avec `limit=1` : six réponses, même ordre. | | |
| 8 | Ben : réutiliser le curseur de l'étape 7 avec `from=1950-01-01`, sur un autre document, ou sous le jeton d'Ada | 400 `INVALID_CURSOR` dans les trois cas. | | |
| 9 | Ada : timeline du document `restricted` | 404. Ben : 200 avec sa page. | | |
| 10 | Membre d'une autre organisation : timeline du premier document ; Ben : timeline d'un identifiant inconnu | 404 dans les deux cas (INV-5). | | |
| 11 | Journal | Aucune entrée pour ces lectures. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 19/12/2026 | task/E8.3-timeline | non jouée | Écrite avec la tâche ; couverte par `test_timeline_api.py` et `test_timeline_rules.py`. Les pages retirées sont absentes de la vue jusqu'à E12. |
