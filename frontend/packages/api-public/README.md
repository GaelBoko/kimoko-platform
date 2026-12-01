# @kimoko/api-public

Client TypeScript typé de l'API publique en lecture seule (`/public/v1`), utilisé par le portail `apps/portal`.

- `src/schema.d.ts` est **généré** depuis `contracts/openapi-public.json` par `openapi-typescript` : ne jamais le modifier à la main (CLAUDE.md §6, §9.3).
- `src/index.ts` expose `createPublicApiClient`, une fine enveloppe d'`openapi-fetch` typée par ce schéma.
- Régénération : `make openapi` à la racine (contrat puis client), ou `pnpm --filter @kimoko/api-public generate` depuis `frontend/`.

C'est le seul client d'API que le portail a le droit d'importer (INV-3, ADR 0003).
