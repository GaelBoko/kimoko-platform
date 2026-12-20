# RCT-E9-02 — Rejouer le jeu d'évaluation de la recherche

| | |
|---|---|
| Tâche | E9.4 |
| Version minimale | `main` après fusion d'E9.4 |
| Durée | ~5 min |
| Règles vérifiées | ROAD-04, critère « ≥ 90 % en top 5 », ADR 0054, ADR 0056 |

## Objectif

Vérifier que le score de pertinence de la recherche se mesure et se rejoue d'une commande, qu'il affiche le détail par catégorie et les requêtes ratées, et qu'il échoue sous le seuil de 90 %.

## Prérequis

- Docker démarré (les tests utilisent Testcontainers) ; `uv sync` fait dans `backend/`.
- Ne dépend pas de `make dev` : le corpus est fictif et créé dans une base de test jetable.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `make eval-search` | Un test passé ; le rapport affiche `x/42 (yy %) dans les 5 premiers (seuil 90 %)`, le score par catégorie, `Sans réponse attendue : 6/6 sans résultat`, `Limites connues : 2/2 toujours non trouvées`, puis chaque requête ratée (identifiant, catégorie, texte, page attendue, rang). | | |
| 2 | Relancer la commande | Le même score (le jeu est déterministe). | | |
| 3 | Dans `backend/tests/fixtures/search_eval/queries.yaml`, remplacer la page attendue de cinq requêtes par une autre page, relancer, puis `git checkout` du fichier | Le test échoue (« rate < 0,9 ») et le rapport liste les requêtes devenues ratées. | | |
| 4 | `cd backend && uv run pytest tests/unit/search -q` | Les tests de forme du jeu (50 requêtes, clés existantes, catégories) et de calcul du score passent. | | |

## Remise en état

`git checkout backend/tests/fixtures/search_eval/queries.yaml` après l'étape 3.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 20/12/2026 | task/E9.4-search-eval | non jouée | Écrite avec la tâche. Mesure du 20/12 : 40/42 (95 %) ; ratés : « vendre arachide » (les formes `vendre` et `vendent` n'ont pas la même racine) et « réparer toit » (`toit` et `toiture`). |
