# Rapport de fin d'epic E9 — Recherche privée

- Date : 20/12/2026
- Branche : `docs/E9-rapport-fin-epic`, depuis `main` (b370dcf)
- Rédigé par : Claude Code, pour Gael

**État : les quatre tâches de l'epic (back-end et front) sont fusionnées dans `main`. Un critère reste à confirmer : le scénario e2e P10 existe mais n'a pas été rejoué ici (voir « Critères d'acceptation »).**

Avancement de la phase 1 : **58 tâches sur 93, soit environ 62 %**. C'est le décompte du rapport E8 (54) plus E9.1, E9.2, E9.3 et E9.4. Il n'a pas été recompté ligne par ligne dans `docs/ROADMAP.md` (voir le rapport E8 pour l'écart de décompte).

## Ce qui est livré

| Tâche | Livraison |
|---|---|
| E9.1 Moteur | PR n°52 (merge commit a3642e8) : `SearchBackend` et `PostgresFtsBackend`. Une instruction à trois CTE ; droits en sous-requêtes de `documents` (`readable_document_ids`, `visible_draft_page_ids`) ; archivées par `ts_rank_cd` sur `search_vector` (`french_unaccent`), brouillons de l'utilisateur par `word_similarity` ; `total_estimate` calculé dans le filtre de droits. Aucune migration. ADR 0054 |
| E9.2 Endpoint | PR n°53 (merge commit 304ff93) : `GET /api/v1/search` (extrait avec `<mark>` seul, plages de mots, citation, curseur lié à la requête et à l'appelant, filtres document, période, type de bloc, état). ADR 0055 (`search` dépend de `identity`). Fiche RCT-E9-01 |
| E9.3 Écran Recherche | PR n°54 (merge commit 3ee9342) : écran « Recherche », extraits surlignés, citation, ouverture de la page au passage trouvé, filtres, pagination ; client `api-private` régénéré (6644af8). Fiche RCT-E9-02 |
| E9.4 Jeu d'évaluation | PR n°55 (merge commit b370dcf, parents 3ee9342 et 14725d3, vérifié par `git fetch`) : corpus fictif (36 pages archivées, 3 brouillons), 50 requêtes, score en top 5, `make eval-search`. ADR 0056. Fiche RCT-E9-03 (renumérotée : RCT-E9-02 était prise par E9.3) |

ADR 0054, 0055 et 0056 sont **proposés**, à accepter par Gael. Fiches de recette RCT-E9-01, 02 et 03 : indexées, **non jouées** (démonstrations en pause).

## Critères d'acceptation

| Critère | Vérifié par | Réserve |
|---|---|---|
| ⛔ P10 passe en e2e | `frontend/e2e/tests/p10-search.spec.ts` (E9.3) | **Non rejoué ici.** Le scénario cherche un mot dans les brouillons de l'auteur, ouvre la page au passage et vérifie qu'un autre membre ne voit rien. Les pages archivées exigent toute la chaîne de reconnaissance (OCR) : elles sont couvertes par les tests Vitest (`search.test.tsx`, `searchPassages.test.ts`) et par les tests du back-end, pas par le e2e. Le e2e n'est pas exécuté en CI (décision de Gael, 17/12) |
| Bonne page dans les 5 premiers pour ≥ 90 % des requêtes | `tests/integration/search/test_search_eval.py`, `make eval-search` | **95 % (40 sur 42)** le 20/12/2026 sur le corpus fictif. Deux ratés : « vendre arachide » (`vendre` et `vendent` n'ont pas la même racine) et « réparer toit » (`toit` / `toiture`). Le jeu n'a pas été ajusté. Le critère de la ROADMAP prévoit aussi une réévaluation sur un échantillon du fonds réel : **non faite** |
| ⛔ Aucun résultat d'une autre organisation ni du brouillon d'un autre auteur (canaris) | `test_postgres_fts_backend.py` (autre organisation, brouillon d'autrui, document `restricted`, visiteur ; le compteur ne bouge pas) et `test_search_api.py` (autre organisation, brouillon sans numéro ni citation) | Les canaris sont dans `tests/integration/search/`, pas dans `tests/invariants` ni `tests/security` : aucun test de ces dossiers ne cite la recherche |
| Les termes de recherche n'apparaissent dans aucun journal (DEP-10, SEC-06) | `test_search_api.py::test_the_words_searched_reach_no_log_and_no_journal` | La fiche RCT-E9-01 (étape 12) refait le contrôle à la main : non jouée |

## Vérifications

- Back-end : `pytest tests/unit/search tests/integration/search` donne **48 réussis**, 0 échec (4 min 57 s), lancé le 20/12/2026 sur db100ce. Le back-end n'a pas changé depuis (aucune différence dans `backend/` entre db100ce et `main`).
- Front : `vitest run tests/search.test.tsx tests/searchPassages.test.ts` donne **18 réussis** sur `main` (b370dcf).
- `make lint` : vert sur la branche d'E9.4 après la fusion de `main` (14725d3), puis fusionnée sans changement.
- **Non refaits** : la suite complète du back-end et celle du front, le e2e P10, `make eval-search` sur `main`. Le défaut de test instable signalé en E8 (`test_audit_log.py`, pool de connexions) n'a donc pas été revérifié.

## Divergences corrigées et écarts

- ARCHITECTURE §14 et dossier technique §12.3 citaient `tests/eval/search_queries.yaml` : remplacé par `tests/fixtures/search_eval/` (chemin de la ROADMAP, ADR 0056).
- ARCHITECTURE §10 prévoyait la tâche `search.index_page` : supprimée (l'index est la colonne générée `search_vector`, ADR 0054).
- **Numéro de fiche en collision** : le back-end et le front ont chacun pris RCT-E9-02 dans deux PR parallèles ; le conflit sur `docs/recette/README.md` a été résolu en renumérotant la fiche du back-end en RCT-E9-03.
- **Titre non indexé** : une page dont seul le titre correspond n'est pas trouvée (ADR 0054, point 5). Deux requêtes du jeu le tracent comme « limites connues », hors score.
- **Échelles de scores mêlées** avec `state=all` (FTS pour les archivées, similarité de trigrammes pour les brouillons) : acceptée en phase 1, à revoir avec la recherche hybride.
- **`total_estimate`** compte les pages correspondantes à chaque requête : acceptable au volume du pilote, à réévaluer (cache ou plafond) si la mesure l'exige (ADR 0054).
- **Visionneuse** : les boîtes de mise en page des surlignages sont reportées ; `highlights` ne donne que des plages de mots.
- Aucune démonstration 🎬 jouée (P10 : chercher, ouvrir au bon passage surligné, vérifier les absences).

## Reporté (avec sa tâche cible)

- **e2e P10 sur une page archivée** : exige la chaîne d'import et d'OCR dans la stack du e2e ; non planifié.
- **Réévaluation du score sur un échantillon du fonds réel** : procédure à définir.
- **Formes `vendre` / `vendent`, `toit` / `toiture`** : amélioration du moteur (dictionnaire, synonymes ou hybride) par tâche et ADR distincts.

## Pour clore l'epic

1. Rejouer le e2e P10 sur `make dev` (ou accepter qu'il ne soit pas exécuté en CI) et le noter ici.
2. Jouer RCT-E9-01, 02 et 03 quand les démonstrations reprennent.
3. Accepter ou corriger les ADR 0054, 0055 et 0056.
4. Recalculer l'avancement de la phase 1, puis démarrer E10 sur instruction.
