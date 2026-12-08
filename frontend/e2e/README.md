# Tests de bout en bout (Playwright)

Parcours P1 et P2 (`CLAUDE.md` §1.4). Ils ne démarrent rien : une pile doit tourner (`make dev`).

## Préalables

- `author@dev.local` : membre de l'organisation avec le rôle `author`.
- `guest@dev.local` : second membre actif de la même organisation, sans rôle `archivist` ni `org_admin`.
- Un navigateur : `corepack pnpm --filter @kimoko/e2e exec playwright install chromium`, ou `E2E_CHANNEL=chrome` pour le Chrome du poste.

Les parcours créent des documents fictifs et les laissent en place : à lancer sur une pile de développement seulement.

## Lancer

```bash
make e2e                                   # ou : corepack pnpm --filter @kimoko/e2e e2e
```

| Variable                                   | Défaut                         | Rôle                                                                              |
| ------------------------------------------ | ------------------------------ | --------------------------------------------------------------------------------- |
| `E2E_BASE_URL`                             | `https://app.kimoko.localhost` | Application à tester                                                              |
| `E2E_CHANNEL`                              | Chromium de Playwright         | `chrome` pour utiliser Chrome                                                     |
| `E2E_HOST_RULES`                           | —                              | Règles de résolution de Chrome, par exemple pour un proxy sur un autre port       |
| `E2E_AUTHOR`, `E2E_MEMBER`, `E2E_PASSWORD` | comptes de développement       | Comptes utilisés                                                                  |
| `E2E_NO_STORAGE`                           | —                              | `1` : la pile n'a pas de stockage objet ; l'étape « image » est sautée et annotée |
