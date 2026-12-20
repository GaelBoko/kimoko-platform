# 0056 — Jeu d'évaluation de la recherche : corpus fictif, 50 requêtes, score en top 5

- Statut : proposé
- Date : 20/12/2026
- Tâche : E9.4 (ROAD-04)
- Règles concernées : INV-4, INV-9, DB-14 ; critère du pilote « la recherche retrouve la bonne page » (ROADMAP)

## Contexte

Le critère de la roadmap est « la bonne page est dans les 5 premiers résultats pour au moins 90 % des requêtes », mesurable et rejouable. Le dossier technique §12.3 et ARCHITECTURE §14 plaçaient le jeu dans `tests/eval/search_queries.yaml` ; la ROADMAP (E9.4) le place dans `tests/fixtures/search_eval/`.

## Décision

1. **Emplacement** : `backend/tests/fixtures/search_eval/` (chemin de la ROADMAP, qui prime sur le dossier technique ; ARCHITECTURE §14 et dossier technique §12.3 sont corrigés). Fichiers : `corpus.yaml` (trois fonds archivés de douze pages et un carnet de trois brouillons, tout est fictif), `queries.yaml` (50 requêtes), `loader.py`, `scoring.py` (fonction pure).
2. **Clés stables** : une page se désigne par `<fonds>-<page>` ; le jeu ne dépend d'aucun UUID.
3. **Requêtes** : 42 avec une page attendue (accents et majuscules, formes fléchies, expressions entre guillemets, plusieurs mots, mots rares, titre et texte, nombres, brouillons avec `state=draft`), 6 sans réponse, 2 « limites connues ».
4. **Score** : `trouvées dans les 5 premiers / requêtes avec une page attendue ≥ 90 %`. Les requêtes sans réponse doivent renvoyer **zéro résultat** (contrôle séparé, 100 %). Les limites connues (page trouvée par son titre seul, ADR 0054 point 5) ne sont pas dans le score : elles sont signalées, et le rapport indique si le moteur y répond désormais.
5. **Rejeu** : `make eval-search` joue `tests/integration/search/test_search_eval.py` (PostgreSQL réel, requêtes jouées sous le vrai `AccessPolicy` d'un auteur) et affiche le score par catégorie et les ratés. Le même test échoue sous 90 % et fait partie de `make test`. Des tests unitaires vérifient la forme du jeu et le calcul du score.
6. **Le jeu n'est pas ajusté pour réussir** : un raté est rapporté tel quel ; corriger le moteur ou le classement relève d'une tâche et d'un ADR distincts.

## Options écartées

- Compter les 50 requêtes dans un seul score : mélangerait « bonne page » et « rien à trouver ».
- Compter les limites connues comme des ratés : forcerait à changer le moteur dans cette tâche.
- Un jeu écrit sur des données réelles du pilote : interdit (CLAUDE.md §10.6) ; à réévaluer sur un échantillon du fonds réel par une procédure à part.

## Conséquences (code, données, migration, réversibilité)

Aucune migration, aucun code de production. Le score n'a de sens que sur le moteur FTS de la phase 1 ; en phase 2 le même jeu compare FTS et recherche hybride (ARCHITECTURE §14). Le corpus fictif est petit (36 pages) : le score mesure la pertinence de la configuration `french_unaccent`, pas le passage à l'échelle.
