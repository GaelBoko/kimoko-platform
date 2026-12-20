# 0054 — Recherche privée : une requête unique, droits en sous-requêtes, classement et estimation

- Statut : proposé
- Date : 20/12/2026
- Tâche : E9.1 (complété en E9.2 par les `highlights` de l'API)
- Règles concernées : INV-4, INV-5, INV-9, R21, R1, H-20, H-21, DB-02, DB-14

## Contexte

La recherche privée (P10) lit `page_text.search_vector` (pages archivées) et `block.text_plain` (brouillons de l'utilisateur). Les droits vivent dans `documents` (`DocumentRule`, `draft_visibility`) et la requête doit les appliquer avant le classement, le comptage et la pagination (INV-4). ARCHITECTURE §14 prévoit une tâche `search.index_page` sur `PageTextUpdated`, mais `search_vector` est une colonne générée avec un index GIN : il n'y a rien à indexer en plus.

## Décision

1. **Droits en sous-requêtes de la même instruction.** `documents` expose `readable_document_ids(policy)` et `visible_draft_page_ids(policy)` (façade `api.py`), deux `Select` produits par `AccessPolicy.filter_query(search.private, …)`. `search` les met dans `page.document_id IN (…)` et `page.id IN (…)` : la règle de `documents` reste la seule (H-21, R1) et `search` ne connaît pas ses tables de droits. `DocumentRule` est enregistrée aussi pour `search.private` (même ligne de matrice que `document.read`).
2. **Tables de lecture propres à `search`** (`repositories/tables.py`, lecture seule) : `page_text`, `page`, `block`, `document` ; aucun nouveau droit SQL (`app_rw` lit déjà `page_text`).
3. **Une instruction, trois CTE** : `hits` (un bloc par ligne, avec les droits), `best` (le meilleur bloc de chaque page, `DISTINCT ON`), puis page de résultats par curseur à clé `(score, page_id)` ; `total_estimate` est le `count` de `best`, donc **dans** le filtre de droits. Le surlignage (`ts_headline`) n'est calculé que pour les lignes de la page rendue.
4. **Classement.** Archivées : `ts_rank_cd(search_vector, websearch_to_tsquery('app.french_unaccent', q), 32)` (rang dans [0, 1[) + 0,5 si le titre de la page correspond aussi. Brouillons : `word_similarity` (`pg_trgm`, opérateur `<%`, index `ix_block_text_trgm`). Avec `state=all` les deux échelles se mêlent : acceptable en phase 1 (les brouillons sont ceux de l'utilisateur).
5. **Titre seul.** Une page dont seul le titre correspond n'est pas trouvée (le titre n'est pas indexé ; seul le texte reconnu l'est). Le titre ne fait que remonter une page déjà trouvée.
6. **Extrait et surlignage.** La base marque les correspondances avec deux caractères de l'usage privé (U+E000, U+E001) ; `render_snippet` échappe le HTML puis les convertit en `<mark>` (seule balise possible). `highlights` = plages de mots (séparés par des blancs) du texte du bloc, calculées sur le texte entier marqué par `ts_headline`, sans lire le fichier de positions ; les boîtes de mise en page de la visionneuse sont reportées.
7. **Pas de tâche `search.index_page`**, pas de table d'index, pas de migration. Pages `withdrawn` exclues (`state = 'archived'`, H-02).
8. **Aucun journal.** La requête n'est jamais journalisée (SEC-06, DEP-10) ; une lecture n'écrit pas dans le journal d'audit.

## Options écartées

- **Filtrer après classement** : interdit (INV-4).
- **Jointure directe sur les tables de `documents`** : violerait les frontières de modules et dupliquerait la règle.
- **Tâche d'indexation sur `PageTextUpdated`** : l'index est déjà maintenu par PostgreSQL.
- **Compteur exact global** : fuite possible ; le compteur n'est qu'une estimation calculée dans les droits.

## Conséquences (code, données, migration, réversibilité)

Aucune migration, aucune écriture. `documents.api` gagne deux fonctions et `DocumentRule` un enregistrement ; `search` gagne `SearchBackend`, `PostgresFtsBackend` et leurs types. Remplacer le moteur (hybride en phase 2, OpenSearch ensuite) ne touche que `services/`. Coût : `total_estimate` compte les pages correspondantes à chaque requête ; acceptable au volume du pilote, à réévaluer (cache ou plafond) si la mesure l'exige.
