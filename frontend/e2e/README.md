# Tests de bout en bout (Playwright)

Parcours P1, P2, P5, P8, P9 et P10 (`CLAUDE.md` §1.4). Ils ne démarrent rien : une pile doit tourner (`make dev`). P5 (`p5-publish-checks.spec.ts`) exige une pile qui expose les endpoints de publication et dont le worker exécute les contrôles.

P8 et P9 (`p8-p9-portal.spec.ts`) partent d'une publication faite dans l'application, avec un bloc de texte et une image exclus, puis visitent le portail sans compte. Ils exigent en plus `worker-ingest` (texte saisi et images reconnues), `clamav`, `worker-publisher`, `public-api` et `portal`. Un canari vérifie que le contenu exclu n'apparaît ni sur le portail, ni dans l'API publique, ni en OAI-PMH, ni dans la copie PDF (lue avec `pdfjs-dist`).

Le projet `pwa` (`pwa.spec.ts`) est le seul où le service worker est actif : il vérifie que le cache ne contient que l'application, jamais une réponse de l'API, et que l'application se recharge hors connexion. Il exige une image `web` construite (pas le serveur de développement). Les deux autres projets bloquent le service worker, qui répondrait à la place du réseau.

## Préalables

- `author@dev.local` : membre de l'organisation avec le rôle `author`.
- `guest@dev.local` : second membre actif de la même organisation, sans rôle `archivist` ni `org_admin`.
- Un navigateur : `corepack pnpm --filter @kimoko/e2e exec playwright install chromium`, ou `E2E_CHANNEL=chrome` pour le Chrome du poste.

Les parcours créent des documents fictifs et les laissent en place : à lancer sur une pile de développement seulement.

## Préparer une pile neuve

Sur une pile fraîche (`make dev`, `make migrate`, `make bootstrap`), les deux comptes n'ont pas encore de compte applicatif ni d'adhésion. Le script `scripts/prepare-members.mjs` les connecte une fois, puis les rattache à l'organisation principale (`author` avec le rôle `author`) par SQL, dans le conteneur `kimoko-database` :

```bash
corepack pnpm --filter @kimoko/e2e exec node scripts/prepare-members.mjs
```

Variables : `E2E_DB_CONTAINER` (défaut `kimoko-database`), `E2E_ORG_SLUG` (défaut `plateforme`), et celles du tableau ci-dessous. C'est ce que fait le workflow `.github/workflows/e2e.yml`.

## Lancer

```bash
make e2e                                   # ou : corepack pnpm --filter @kimoko/e2e e2e
```

| Variable                                   | Défaut                             | Rôle                                                                              |
| ------------------------------------------ | ---------------------------------- | --------------------------------------------------------------------------------- |
| `E2E_BASE_URL`                             | `https://app.kimoko.localhost`     | Application à tester                                                              |
| `E2E_PORTAL_URL`                           | `https://portail.kimoko.localhost` | Portail à tester                                                                  |
| `E2E_CHANNEL`                              | Chromium de Playwright             | `chrome` pour utiliser Chrome                                                     |
| `E2E_HOST_RULES`                           | —                                  | Règles de résolution de Chrome, par exemple pour un proxy sur un autre port       |
| `E2E_AUTHOR`, `E2E_MEMBER`, `E2E_PASSWORD` | comptes de développement           | Comptes utilisés                                                                  |
| `E2E_NO_STORAGE`                           | —                                  | `1` : la pile n'a pas de stockage objet ; l'étape « image » est sautée et annotée |
