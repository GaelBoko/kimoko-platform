# RCT-E11-06 — Consulter le catalogue public

| | |
|---|---|
| Tâche | E11.4a |
| Version minimale | `main` après fusion d'E11.4a |
| Durée | ~30 min |
| Règles vérifiées | INV-3, INV-9, API-17, ADR 0074 ; API_SPECIFICATION §10.1, §10.4 |

## Objectif

Vérifier que l'API publique sert le catalogue (organisations, publications, détail) avec ses filtres, ses tris et sa pagination, que le cache et le CORS sont posés, qu'une publication retirée, suspendue ou expirée répond `404`, que la limite de débit répond `429` avec `Retry-After`, et que `/ready` sonde le bucket `public`.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; les conteneurs `public-api` et `worker-publisher` tournent.
- Deux publications `published` d'une même organisation (voir RCT-E11-04) : l'une avec une date de document et le mot `canarie11a` dans le titre, l'autre sans date. Une troisième, d'une autre organisation, si possible.
- Raccourcis : `PUB=https://portail.kimoko.localhost/public/v1` (certificat de développement : ajouter `-k` à `curl` si besoin) ; `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'` et `SQL_PUB='docker exec -u postgres kimoko-database psql -d kimoko_public -c'`. `<org>` et `<slug>` désignent les slugs d'une publication de départ.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -sk $PUB/ready` | `200`, `{"status":"ok","checks":{"database":"ok","bucket":"ok"}}`. | | |
| 2 | `curl -sk $PUB/organizations` | Liste des organisations ayant une publication active (`slug`, `name`), `next_cursor` nul. Aucun identifiant interne. | | |
| 3 | `curl -sk $PUB/organizations/<org>` ; puis avec un slug inconnu | `200` avec `slug`, `name`, `presentation` ; `404` problem+json pour le slug inconnu. | | |
| 4 | `curl -sk "$PUB/publications"` | Publications actives, les plus récemment publiées d'abord ; chaque entrée : `org`, `slug`, `title`, `date`, `published_at`, `public_page_count`. Aucun identifiant interne, aucune page ni bloc. | | |
| 5 | Filtres : `?org=<org>`, `?type=…`, `?category=…`, `?q=canarie11a`, `?q=CANARIE11A`, `?q=%25` | Chaque filtre réduit la liste comme attendu ; `q` ignore la casse ; `%` est cherché littéralement (aucun résultat sauf titre contenant `%`). | | |
| 6 | Dates : `?from=<année>-01-01&to=<année>-12-31` d'une publication datée | La publication datée apparaît ; la publication sans date est absente dès qu'un filtre de date est donné. | | |
| 7 | Tris : `?sort=title`, `?sort=date`, `?sort=recent`, `?sort=autre` | Ordre alphabétique des titres ; ordre des dates avec les publications sans date en dernier ; récent d'abord ; `422 VALIDATION_ERROR` pour une valeur inconnue. | | |
| 8 | Pagination : `?limit=1`, puis `?limit=1&cursor=<next_cursor>` ; `?limit=0`, `?limit=201` | Une entrée par page, `next_cursor` jusqu'à la dernière page, sans doublon ni oubli ; `422` hors de 1 à 200. | | |
| 9 | Curseur d'un autre tri : reprendre le `next_cursor` de l'étape 8 avec `&sort=title` ; curseur modifié d'un caractère | `400 INVALID_CURSOR` dans les deux cas. | | |
| 10 | `curl -sk -i $PUB/publications/<org>/<slug>` | `200` ; métadonnées, `license`, `download_terms`, `download_allowed`, `expires_at`, `public_page_count`. En-têtes : `Cache-Control: public, s-maxage=300`, `ETag: W/"…"`, `Surrogate-Key: pub-<identifiant de la publication>`. | | |
| 11 | Même requête avec `-H 'If-None-Match: <ETag>'` | `304` sans corps, mêmes en-têtes de cache. | | |
| 12 | `curl -sk -i -H 'Origin: https://exemple.test' $PUB/publications` | `Access-Control-Allow-Origin: *`, aucun `Set-Cookie`, aucun `Access-Control-Allow-Credentials`. | | |
| 13 | Fin de vie : `$SQL_PUB "UPDATE pub.publication SET expires_at = now() - interval '1 day' WHERE slug = '<slug>'"` (base de dev), puis détail et liste | Détail : `404` ; absente de la liste et de `/organizations` si c'était la dernière de l'organisation. Même `404` pour une publication retirée (RCT-E11-05, étape 8) : aucune mention de modération (API-17). | | |
| 14 | Limite de débit : `for i in $(seq 1 320); do curl -sk -o /dev/null -w '%{http_code}\n' $PUB/publications; done \| sort \| uniq -c` | Environ 300 réponses `200` ou `304`, puis des `429` ; une réponse `429` porte `Retry-After` (secondes) et un corps problem+json `RATE_LIMITED`. Au bout de la minute, `200` de nouveau. | | |
| 15 | Canari : placer `canarie11b` dans un document privé non publié, puis `?q=canarie11b` et `GET $PUB/publications` | Aucun résultat ; la chaîne n'apparaît dans aucune réponse (INV-3, INV-9). | | |
| 16 | `docker logs kimoko-public-api \| grep -c canarie11` | `0` : ni titre ni paramètre de requête dans les journaux techniques (DEP-10). | | |

## Remise en état

Base de développement seulement : remettre `expires_at` à `NULL` (étape 13) ou `make reset-dev` puis `make migrate seed`. Le compteur de débit se remet à zéro au redémarrage du conteneur `public-api`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 25/12/2026 | task/E11.4a-public-api-catalog | | non jouée | Écrite avec la tâche (démos en pause). |
