# RCT-E11-08 — Rechercher dans les publications publiques

| | |
|---|---|
| Tâche | E11.4c |
| Version minimale | `main` après fusion d'E11.4c |
| Durée | ~30 min |
| Règles vérifiées | INV-4, INV-9, H-02, API-17, DEP-10, ADR 0076 ; API_SPECIFICATION §10.1, §10.4 ; P9 |

## Objectif

Vérifier que la recherche publique ne trouve que des pages publiées de publications actives, sur plusieurs organisations, qu'elle ignore les accents, que le titre seul ne suffit pas, que les filtres s'appliquent avant le classement et l'estimation, et qu'aucun contenu privé, suspendu, expiré ou retiré n'en sort.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `public-api` et `worker-publisher` tournent.
- Deux organisations ayant chacune une publication `published` (voir RCT-E11-04) dont le texte contient le mot `marché` ; une page sans titre ; une page datée et une page sans date.
- Le mot `canarie11d` dans : un document privé non publié, un bloc exclu d'une publication, une publication ensuite suspendue (RCT-E12 ou `UPDATE pub.publication SET is_active = false` en dev).
- Raccourci : `PUB=https://portail.kimoko.localhost/public/v1` (ajouter `-k` à `curl` si besoin).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -sk "$PUB/search?q=marché"` | `200` ; pages des deux organisations ; chaque résultat : `publication` (`org`, `slug`, `title`), `number`, `title`, `date`, `snippet`, `citation`, `permalink`, `page` ; `total_estimate` ; aucun identifiant interne. | | |
| 2 | `?q=MARCHE` | Mêmes résultats (accents et casse ignorés). | | |
| 3 | `?q=<mot présent seulement dans le titre d'une publication>` | Aucun résultat, `total_estimate: 0` (le titre seul ne suffit pas). | | |
| 4 | `snippet` d'un résultat | Texte échappé ; la seule balise est `<mark>` autour des mots trouvés. | | |
| 5 | `&org=<slug>`, `&type=<type>`, `&category=<catégorie>`, `&from=AAAA-MM-JJ`, `&to=AAAA-MM-JJ` | Seules les pages correspondantes ; `total_estimate` suit le filtre ; une page sans date disparaît dès que `from` ou `to` est donné. | | |
| 6 | `&limit=1` puis `&cursor=<next_cursor>` jusqu'à la fin | Chaque résultat une seule fois, dans l'ordre de la requête sans `limit` ; `total_estimate` identique sur chaque page. | | |
| 7 | Reprendre le curseur avec un autre `q` ou un autre filtre ; curseur altéré | `400 INVALID_CURSOR`. | | |
| 8 | `?q=`, `?q=%20%20`, `q` de 201 caractères, `limit=0`, `limit=101`, `from` postérieur à `to` | `422 VALIDATION_ERROR`. | | |
| 9 | `curl -sk -i "$PUB/search?q=marché"` | `Cache-Control: public, s-maxage=300`, `ETag`, `Surrogate-Key` des publications présentes ; `304` avec `If-None-Match`. | | |
| 10 | Plus de 60 requêtes en une minute depuis la même adresse | `429 RATE_LIMITED` avec `Retry-After` ; les autres routes publiques restent servies. | | |
| 11 | `?q=canarie11d` | Aucun résultat, `total_estimate: 0`. | | |
| 12 | Retirer une page (H-02) ou laisser expirer une publication (`expires_at` dépassé), puis chercher un de ses mots | Plus de résultat pour cette page ou cette publication, dès la requête (sans attendre la tâche d'expiration). | | |
| 13 | `docker logs kimoko-public-api` après les étapes précédentes | Aucune occurrence de `q`, de `marché` ni de `canarie11d` (DEP-10). | | |

## Remise en état

Base de développement seulement : annuler les `UPDATE` de dev, ou `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 25/12/2026 | task/E11.4c-public-search | | non jouée | Écrite avec la tâche (démos en pause). |
