# 0076 — Recherche publique : correspondance par le texte, estimation plafonnée, pas de surlignage

- Statut : proposé
- Date : 25/12/2026
- Tâche : E11.4c
- Règles concernées : API_SPECIFICATION §10.1, §10.4 ; INV-4, INV-9 ; API-17, H-02, DEP-10 ; ADR 0054, 0055, 0074, 0075

## Contexte

`API_SPECIFICATION.md` §10.1 prévoit `GET /public/v1/search?q=&org=&type=&category=&from=&to=&cursor=` (P9) sans en détailler la réponse ; `DATABASE_DESIGN.md` §17 demande « le même algorithme » que la recherche privée (§9.10, ADR 0054). Trois points ne sont pas tranchés par le pack :

- `pub.search_entry.title_cache` vaut le titre de la page, ou **celui de la publication** quand la page n'en a pas. Avec le seul `search_vector`, chercher le titre d'une publication renverrait toutes ses pages sans titre, alors que la recherche privée exige que la page corresponde par son texte.
- `total_estimate` (§3) ne doit jamais être un compteur exact global, ni coûter un parcours complet de l'index à chaque requête.
- `highlights` (§9.10) suppose les plages de mots d'un bloc ; `pub.search_entry` ne garde qu'un texte par page, sans lien vers les blocs.

Par ailleurs, une publication suspendue garde ses entrées de recherche (seul `is_active` passe à faux, `DATABASE_DESIGN.md` §16) et une publication expirée les garde jusqu'à son retrait (tâche d'expiration d'E12).

## Décision

1. **Une seule instruction** sur `pub.search_entry`, jointe à `pub.page`, `pub.publication` et `pub.organization` : les correspondances (`hits`), l'estimation et la page de résultats viennent de la même sélection filtrée (INV-4, INV-9). Filtres : publication active et non expirée à l'heure de la requête (API-17), mention de page retirée exclue (H-02), `org` (slug), `type` (type de document), `category`, `from` et `to` sur la date de début de la page (une page sans date est exclue dès qu'un des deux est donné).
2. **Correspondance par le texte.** `websearch_to_tsquery('pub.french_unaccent', q)` ; une page n'est trouvée que si la partie poids B du vecteur (texte publié) correspond. Rang : `ts_rank_cd` du texte (normalisation 32), plus 0,5 si la partie poids A (titre) correspond aussi. Comme la recherche privée (ADR 0054), le titre seul ne suffit pas.
3. **`total_estimate`** : nombre de pages correspondantes dans la même sélection filtrée, **plafonné à 1 000** (1 000 signifie « 1 000 ou plus »). Il est identique sur toutes les pages d'un même parcours.
4. **Pas de `highlights` en phase 1.** Le portail surligne la page ouverte avec la route des positions (ADR 0075).
5. **Extrait** : `ts_headline` (un fragment, 12 à 30 mots) avec deux caractères à usage privé comme marques ; ces caractères sont retirés du texte avant le marquage. `ts_headline` retire le balisage du texte ; le reste est échappé et les marques deviennent `<mark>`, seule balise d'un extrait.
6. **Paramètres** : `q` obligatoire, 1 à 200 caractères après suppression des blancs (`422` sur `q`) ; `limit` de 1 à 100, 50 par défaut ; `from` postérieur à `to` : `422` sur `from`. Curseur signé `(score, page)` lié à `q` et aux filtres (`400 INVALID_CURSOR` sinon).
7. **Réponse** : `items` (publication avec organisation, numéro, titre, date, extrait, citation, permalien, chemin de la page dans l'API), `next_cursor`, `total_estimate`. Aucun identifiant interne. En-têtes de cache publics (`s-maxage=300`, `ETag`) et `Surrogate-Key` des publications présentes dans la page de résultats.
8. **Débit et journaux** : 60 requêtes par minute et par adresse (ADR 0074, déjà en place) ; `q` n'est jamais journalisé (journal d'accès d'uvicorn coupé, DEP-10).

## Options écartées

- **Rechercher sur tout `search_vector`** : un titre de publication ramènerait toutes ses pages sans titre.
- **Ne remplir `title_cache` qu'avec le titre de la page** : modifie le publisher et la copie publique existante, pour le même résultat.
- **Compteur exact** : interdit au public (§3) et coûteux sur un grand index.
- **Plages de mots dans `pub.search_entry`** : migration et changement du publisher ; reporté.

## Conséquences (code, données, migration, réversibilité)

- **Code** : `public_api/repositories/search.py`, `routers/search.py`, `snippet.py`, `schemas.py` ; contrat `openapi-public.json` régénéré.
- **Données** : aucune migration ; les index `ix_pub_search_fts` et `ix_pub_search_filters` servent tels quels.
- **Cache** : une page de résultats sans publication ne porte pas de `Surrogate-Key` ; elle expire en 300 s au plus.
- **Réversibilité** : simple ; ajouter `highlights` plus tard est compatible (champ nouveau).
