# 0078 — Portail sans cache et adresse du visiteur transmise à l'API publique

- Statut : proposé
- Date : 26/12/2026
- Tâche : E11.6a
- Règles concernées : INV-3, ADR 0003, ADR 0071, ADR 0074, DEP-09

## Contexte

Le portail (`frontend/apps/portal`) est rendu sur le serveur et lit uniquement `public-api`, par le réseau `edge`, sans passer par le proxy. Deux points en découlent.

`public-api` limite le débit par adresse (ADR 0074) : 60 recherches et 300 autres `GET` par minute. Vus de l'API, tous les appels du portail viennent du conteneur `portal`.

`ARCHITECTURE.md` §16.3 et `DEPLOYMENT.md` §10 prévoient un cache des pages SSR (`s-maxage=300`) avec clés de purge par publication. Aucun cache avec purge n'est déployé : sans `PUBLIC_CACHE_PURGE_URL`, le publisher journalise seulement la purge (ADR 0071, DEP-09).

## Décision

1. **Transmettre `X-Forwarded-For`.** Le portail recopie vers `public-api` l'en-tête `X-Forwarded-For` de la requête du visiteur, et aucun autre en-tête du visiteur (ni cookie). Sans cela, tous les visiteurs partageraient le quota du conteneur. C'est sûr seulement derrière le proxy : `portal` et `public-api` n'ont aucun port publié, et l'en-tête est posé par Caddy.
2. **Aucun cache dans le portail** tant que la purge du publisher est seulement journalisée. Les appels à l'API sont faits avec `cache: "no-store"` (délai 10 s) et les pages répondent `Cache-Control: private, no-cache, no-store`. Une publication retirée disparaît au rechargement. C'est un **écart assumé** au `s-maxage=300` prévu pour les pages du portail. À revoir quand un cache avec purge sera déployé.

## Options écartées

- **Cache de données de Next pendant 300 s** : un contenu retiré resterait affiché jusqu'à cinq minutes, faute de purge.
- **Limite relevée pour le conteneur `portal`** : la limite ne protégerait plus l'API d'un visiteur qui passe par le portail.

## Conséquences (code, données, migration, réversibilité)

- **Code** : `frontend/apps/portal/lib/api.ts` ; `KIMOKO_PUBLIC_API_URL` dans `infra/compose/docker-compose.yml`.
- **Données** : aucune migration.
- **Charge** : chaque affichage d'une page interroge `public-api` (deux appels pour l'accueil comme pour une organisation).
- **Limite de la confiance** : le `Caddyfile` déclare `trusted_proxies static private_ranges`. Un client situé sur une plage privée (réseau local d'un hébergement sur site) peut donc fournir son propre `X-Forwarded-For` et échapper à la limite. Point déjà ouvert par l'ADR 0074 pour les appels directs ; à revoir avec la configuration de production (E15).
- **Réversibilité** : simple, aucun contrat ne change.
