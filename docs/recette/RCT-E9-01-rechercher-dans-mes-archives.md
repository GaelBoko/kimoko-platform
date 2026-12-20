# RCT-E9-01 — Rechercher dans mes archives

| | |
|---|---|
| Tâche | E9.1, E9.2 |
| Version minimale | `main` après fusion d'E9.2 |
| Durée | ~25 min |
| Règles vérifiées | R1, R21, H-21, INV-4, INV-5, INV-9, DEP-10, SEC-06 |

## Objectif

Vérifier, par l'API, que la recherche privée retrouve une page archivée par un mot (accents et formes ignorés), avec extrait surligné, plages de mots et citation. Vérifier aussi qu'elle ne montre jamais ce que l'appelant n'a pas le droit de lire (brouillon d'un autre auteur, document `restricted`, autre organisation), qu'aucun compteur ne bouge à cause de ces contenus, et que le texte cherché n'apparaît dans aucun journal.

## Prérequis

- `make dev` et `make seed`.
- Jetons : Ben (auteur), Ada (autre auteur de la même organisation) et un membre d'une autre organisation.
- Un document « Mouyondzi » de Ben (visibilité `org`) avec une page archivée « Le marché » dont le texte reconnu contient « Les marchés se tenaient chaque samedi à l'école du village. », et un brouillon dont le texte contient le mot unique `canarie9`.
- Un second document de Ben en visibilité `restricted`, avec une page archivée contenant `canarie9`.
- Les chemins sont sous `/api/v1`, avec l'en-tête `X-Organization-Id`.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `GET /search?q=marché` | 200 : une entrée, `page_number`, `snippet` avec `<mark>marchés</mark>`, `highlights` (plages de mots, fin exclue), `citation.text` « Mouyondzi, page N, archivée le JJ/MM/AAAA », `total_estimate = 1`. | | |
| 2 | Ben : `?q=ECOLE`, `?q=marches`, `?q="chaque samedi"` | La même page à chaque fois (accents et formes ignorés). | | |
| 3 | Ben : `?q=canarie9` | Le document `restricted` seulement : le brouillon n'est pas dans la recherche par défaut (`state=archived`). | | |
| 4 | Ben : `?q=canarie9&state=draft`, puis `state=all` | `draft` : le brouillon, `page_number = null`, `citation = null`. `all` : le brouillon et la page archivée. | | |
| 5 | Ada : `?q=canarie9&state=all` | 200, aucune entrée, `total_estimate = 0` (brouillon d'autrui et document `restricted` invisibles). | | |
| 6 | Ada : `?q=marché` | La page de Ben (document `org`, H-21). | | |
| 7 | Membre d'une autre organisation : `?q=canarie9&state=all` | 200, aucune entrée, `total_estimate = 0` (INV-5). | | |
| 8 | Ben : `?q=port&limit=2`, puis la page suivante avec `cursor` | Pas de doublon ni de trou ; `total_estimate` identique à chaque page. | | |
| 9 | Réutiliser ce curseur avec une autre requête `q`, ou sous le jeton d'Ada | 400 `INVALID_CURSOR` dans les deux cas. | | |
| 10 | `?q=` vide, `?limit=0`, `?limit=101`, `?state=tout`, `?from=2020-02-01&to=2020-01-01` | 422 `VALIDATION_ERROR` sur le bon champ. | | |
| 11 | Un archiviste ou un administrateur sans second facteur : `?q=marché` | 403 `MFA_REQUIRED` (SEC-01). | | |
| 12 | Journaux de l'API (sortie de `make dev`) et journal d'audit | Aucune trace de `canarie9` ni de `marché` ; aucune entrée d'audit pour ces lectures (DEP-10, SEC-06). | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 20/12/2026 | task/E9.2-search-endpoint | non jouée | Écrite avec la tâche ; couverte par `test_search_api.py` et `test_postgres_fts_backend.py`. Le surlignage dans la visionneuse est E9.3 (front). |
