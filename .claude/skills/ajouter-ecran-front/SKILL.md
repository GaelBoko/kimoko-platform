---
name: ajouter-ecran-front
description: Ajouter un écran ou une fonctionnalité front Kimoko (PWA privée apps/web ou portail public apps/portal) : client API généré, i18n, composants de confiance, hors connexion, accessibilité.
---

# Ajouter un écran ou une fonctionnalité front

## Où

- PWA privée : `frontend/apps/web/src/features/<domaine>/` (`CLAUDE.md` §7.3, `docs/ARCHITECTURE.md` §16.2).
- Portail public : `frontend/apps/portal/app/` (Next.js, SSR), qui n'appelle **que** l'API publique (`ARCHITECTURE.md` §16.3).
- Composant d'affichage réutilisable : `frontend/packages/ui/`.

## Règles

- TypeScript `strict`, aucun `any` (`CLAUDE.md` §9.3).
- Client API **généré** (`packages/api-private` ou `api-public`, via `make openapi`) ; aucun type d'API écrit à la main, aucun fichier généré modifié (`CLAUDE.md` §6, §14). Si l'endpoint manque : skill `ajouter-endpoint-api` d'abord.
- Le portail n'importe jamais `packages/api-private` (règle ESLint `no-restricted-imports`).
- État serveur : TanStack Query ; hors connexion : Dexie ; aucun autre store global.
- Textes : **jamais en dur**, clés i18n dans `packages/i18n`, français par défaut (`CLAUDE.md` §9.1, H-16). Le nom du produit vient de `app.name`. Vocabulaire : skill `vocabulaire-kimoko`.
- Statut, origine, validation, source et scellement s'affichent **uniquement** avec `<ContentBadges>`, `<Unsourced>`, `<Citation>`, `<SealBadge>` (`CLAUDE.md` §9.3, `ARCHITECTURE.md` §16.4, `DOMAIN_MODEL.md` §7). Ne jamais réimplémenter leur rendu.
- Un contenu contesté reste visible avec son statut et ses sources contraires (`CLAUDE.md` §0.3, principe 6).
- Hors connexion : aucune action irréversible (archiver, sceller, publier, retirer) possible sans réseau (`CLAUDE.md` §10.1, `SECURITY_MODEL.md` §16) ; connexion faible selon H-24.
- Accessibilité : composants Radix, labels explicites, navigation clavier, axe-core sans violation sur les écrans touchés.

## États obligatoires

Chaque écran qui lit ou écrit des données prévoit, avec un test Vitest pour chacun :

| État | Attendu |
|---|---|
| Chargement | Annoncé (`role="status"`), sans saut de mise en page |
| Vide | Message distinct avec et sans filtre, avec l'action suivante |
| Erreur (réseau, serveur) | Message en français et bouton « Réessayer » |
| 403 | Dit que le droit manque, sans proposer de réessayer |
| 404 | « Introuvable », aussi pour un identifiant mal formé (ne rien révéler) |
| 412 | Conflit expliqué, saisie conservée, rechargement proposé ; mutation `If-Match` avec `retry: false` |
| Succès | Confirmation visible et annoncée |

Aucun texte brut du serveur n'est affiché. Style : skills `front-design-system` et `front-motion` ; vérification : `front-quality-gate`.

## Tests

- Vitest pour la logique et les composants.
- Playwright si l'écran fait partie d'un parcours P1–P12 (`CLAUDE.md` §1.4, §11).
- axe-core sur les écrans touchés.

## Terminé quand

- `pnpm -r typecheck`, `pnpm -r lint`, `pnpm -r test` verts, puis `make lint test`.
- Définition de « terminé » complète : `CLAUDE.md` §13 (notamment i18n et contrat régénéré).
