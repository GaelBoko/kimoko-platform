# Consignes du front

Complète le `CLAUDE.md` de la racine, qui reste prioritaire.

## Coexistence avec le back-end

- La session front ne modifie ni `backend/`, ni `contracts/`, ni `packages/api-*`. Un manque de l'API se **signale**, il ne se contourne pas.
- Une tâche = une branche, fusion `--no-ff` dans la branche d'epic du front, jamais dans celle du back-end ni dans `main`.
- Les agents et skills du front portent le préfixe `front-`.

## Travail d'interface

- Maquettes présentées et **validées avant de coder** une direction ou la refonte d'un écran.
- Direction « Le Registre » : skill `front-design-system` ; mouvement : `front-motion` ; seuils : `front-quality-gate` ; états obligatoires : `ajouter-ecran-front`.
- Une refonte ne change que la présentation : ni API, ni ETag/`If-Match`, ni droits.
- Rôles : `front-designer` (avis), `front-builder` (seul à modifier le code), `front-perf` (mesures), `front-qa` (contrôles).
- Dépendances acceptées pour le socle visuel : `tailwindcss`, `@tailwindcss/vite`, `@radix-ui/react-alert-dialog`, `@radix-ui/react-slot`, `class-variance-authority`, `clsx`, polices hébergées dans le dépôt. Aussi acceptées : `@playwright/test`, `@noble/hashes` (pas encore installée). TipTap : pas maintenant. Toute autre se demande, comme tout ADR.

## Pièges

- Utiliser `corepack pnpm` ; les scripts racine (`lint`, `test`…) appellent `pnpm` nu : préférer `corepack pnpm -r <script>`.
- Deux versions de React (PWA 18, portail 19) : un paquet qui importe ses types sans les déclarer se règle par `packageExtensions` (`pnpm-workspace.yaml`).
- Une liste imbriquée ne doit pas hériter du style de sa liste parente (`.members > li`).
- Tests de bout en bout : `e2e/README.md`.
- Types générés : un champ avec valeur par défaut est obligatoire.
- Mutations avec `If-Match` : `retry: false`.
- Toute écriture de bloc change l'ETag de la page (version partagée dans `PageEditor`).
- Tests d'écran : `resetBetweenTests()` (`apps/web/tests/support.tsx`).
