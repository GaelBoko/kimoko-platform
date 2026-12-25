# 0074 — Limitation de débit en mémoire et adresse du client

- Statut : proposé
- Date : 25/12/2026
- Tâche : E11.4a
- Règles concernées : API_SPECIFICATION §10.4, DEP-10 ; CLAUDE.md §5 (pas de Redis) ; ADR 0003

## Contexte

`API_SPECIFICATION.md` §2 et §10.4 demandent une limitation de débit (« Proxy + middleware ») avec réponse `429` et `Retry-After` : 60 requêtes par minute et par adresse sur la recherche publique, 300 sur les autres `GET` publics. Le pack ne dit ni où se tient le compteur ni comment le service connaît l'adresse du visiteur. CLAUDE.md §5 interdit un service d'infrastructure supplémentaire (Redis) sans ADR, et Caddy n'embarque pas de module de limitation de débit dans l'image épinglée. `public-api` tourne en deux réplicas (`DEPLOYMENT.md`) derrière le proxy.

## Décision

1. **Compteur en mémoire du processus.** Fenêtre fixe, par adresse, par règle (`core/rate_limit.py`, `FixedWindowLimiter`, `RateLimitMiddleware`). Au-delà : `429 RATE_LIMITED` avec `Retry-After` (secondes jusqu'à la fin de la fenêtre). Les valeurs viennent de `RATE_LIMITS` (format `<n>/<second|minute|hour|day>[/ip]`). Aucun chemin ni paramètre de requête n'est conservé : seulement une adresse et un nombre (DEP-10).
2. **La limite est par instance.** Avec N réplicas, la limite effective vaut N fois la valeur configurée (au plus 2 × 300 par minute en pilote). C'est une protection contre l'abus ordinaire, pas un quota contractuel. Un état partagé exigerait un nouveau service (Redis) ou une table PostgreSQL écrite à chaque lecture : écarté pour le pilote.
3. **Adresse du client.** `public-api` n'est joignable que par le proxy (aucun port publié, réseau `edge`). Le service reçoit `FORWARDED_ALLOW_IPS="*"` : uvicorn prend alors l'adresse de `X-Forwarded-For` posé par Caddy. Cette confiance n'est sûre que tant que le service reste derrière le proxy ; si un port était publié, un visiteur pourrait forger l'en-tête et échapper à la limite.
4. **Les règles sont posées par le point d'entrée** (`main_public_api.py`), car `public_api` n'importe que `core.config`, `core.errors`, `core.ids` et `core.clock`. Premier motif correspondant : `/public/v1/search` d'abord, puis tout autre `GET` sous `/public/v1`. `POST /reports` (5 par heure) viendra avec E12.2.

## Options écartées

- **Redis** : service d'infrastructure supplémentaire sans ADR d'architecture (CLAUDE.md §5).
- **Module de limitation de Caddy** : image personnalisée à maintenir.
- **Compteur PostgreSQL** : une écriture par lecture publique, sur la base que le rôle `public_reader` ne peut pas écrire.
- **Ne pas faire confiance à `X-Forwarded-For`** : toutes les requêtes viendraient de l'adresse du proxy et partageraient un seul compteur.

## Conséquences (code, données, migration, réversibilité)

- **Code** : `core/rate_limit.py`, `main_public_api.py` (`rate_rules`), `FORWARDED_ALLOW_IPS` dans `infra/compose/docker-compose.yml`.
- **Données** : aucune migration. Un redémarrage remet les compteurs à zéro.
- **Exploitation** : documenté dans `DEPLOYMENT.md` (§ variables) ; à relire si le nombre de réplicas change ou si un cache de bordure est déployé (les réponses en cache n'atteignent pas le service et ne comptent pas).
- **Réversibilité** : simple. Remplacer le compteur derrière le même middleware (Redis) par un ADR ultérieur n'impose aucun changement de contrat.
