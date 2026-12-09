---
name: front-quality-gate
description: Vérifier qu'un écran ou une tâche du front Kimoko est terminé (commandes, console, performances, accessibilité, responsive) avant de le déclarer fini ou de le fusionner.
---

# Seuils d'un écran terminé

## Commandes (depuis `frontend/`)

```bash
corepack pnpm -r lint
corepack pnpm -r typecheck
corepack pnpm -r test
corepack pnpm format:check
corepack pnpm --filter @kimoko/web build
```

Et depuis la racine : `python backend/scripts/check_forbidden_names.py`.

## En navigateur

- Zéro erreur console inattendue.
- Contraste AA, parcours complet au clavier, focus visible et placé après chaque changement d'écran.
- Cibles ≥ 44 px ; aucun débordement à 375, 768 et 1440 px.
- Un `h1` par écran et un titre d'onglet qui le reprend.
- axe sans violation.

## Mesures (mobile bridé)

| Mesure | Seuil |
|---|---|
| LCP | < 2,5 s |
| CLS | < 0,1 |
| Lighthouse Performance | ≥ 90 |
| Lighthouse Accessibilité | ≥ 95 |

Lighthouse ne voit que l'écran de connexion (jeton en mémoire) : derrière, mesurer avec un navigateur piloté. Pile jetable : `../kimoko-maquettes/audit/` (`audit-stack.sh up|down <dépôt> <dossier de travail>`, images en `:front-audit`, sans stockage objet), à démonter après usage. Ne jamais reconstruire la pile Docker `kimoko`. Outils (`playwright-core`, `lighthouse`) installés hors du dépôt.

## Compte rendu

Donner les résultats réels. Un point non vérifié est écrit « non vérifié ».
