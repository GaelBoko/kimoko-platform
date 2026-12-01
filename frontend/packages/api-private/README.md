# @kimoko/api-private

Client TypeScript typé de l'API privée (`/api/v1`), utilisé par la PWA `apps/web`.

- `src/schema.d.ts` est **généré** depuis `contracts/openapi-private.json` par `openapi-typescript` : ne jamais le modifier à la main (CLAUDE.md §6, §9.3).
- `src/index.ts` expose `createPrivateApiClient`, une fine enveloppe d'`openapi-fetch` typée par ce schéma.
- Régénération : `make openapi` à la racine (contrat puis client), ou `pnpm --filter @kimoko/api-private generate` depuis `frontend/`.

Le portail public ne doit **jamais** importer ce paquet (règle ESLint `no-restricted-imports`, INV-3, ADR 0003).
