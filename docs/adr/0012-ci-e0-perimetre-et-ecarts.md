# 0012 — CI d'E0 : périmètre livré et écarts à `DEPLOYMENT.md` §4 et §14.1

- Statut : accepté (par Gael le 01/12/2026)
- Date : 01/12/2026
- Tâche : E0.4
- Règles concernées : SEC-14 ; DEP-03, DEP-15 ; `DEPLOYMENT.md` §4, §14.1 ; `CLAUDE.md` §9.3, §11

## Contexte

E0.4 demande une CI GitHub Actions : lint, types, contrats d'import, tests (Testcontainers), migrations `upgrade head` puis `downgrade base` sur les deux bases, gitleaks, construction des images. `DEPLOYMENT.md` §14.1 décrit la CI cible de la phase 1, dont plusieurs étapes portent sur des éléments qui n'existent pas encore en E0 (endpoints métier, écrans, parcours). `make ci` était en outre cassé : `Dockerfile.ingest` et les Dockerfiles `web`/`portal` manquaient (`make images`), ainsi que `kimoko openapi` et les paquets `@kimoko/api-*` (`make openapi`).

## Décision

1. **Workflows livrés en E0** (actions épinglées par empreinte de commit, jeton en lecture seule) :
   - `backend.yml` : ruff, mypy strict, import-linter, `check_module_boundaries.py`, `check_forbidden_names.py` ; pytest sans `slow` (Testcontainers, snapshot OpenAPI compris) ; `make migrations-check` (`upgrade head` → `downgrade base` → `upgrade head` sur les deux bases).
   - `frontend.yml` : ESLint, Prettier, tsc, Vitest, construction de `web` et `portal`.
   - `security.yml` (PR et quotidien) : gitleaks sur tout l'historique, pip-audit, `pnpm audit --audit-level high`.
   - `images.yml` (**nouveau, absent du tableau §14.1**) : `make images` à chaque PR, sans publication. La construction des images est exigée par E0.4, alors que `release.yml` ne tourne que sur étiquette.
2. **gitleaks** tourne avec l'image Docker épinglée par empreinte, la même que celle de `tests/security/test_gitleaks.py`, et non avec l'action `gitleaks/gitleaks-action` (licence exigée pour les organisations, image non épinglable).
3. **Étapes reportées**, chacune à ajouter par la tâche qui crée son objet :

   | Étape §14.1 / §4 | Reportée à | Raison |
   |---|---|---|
   | Schemathesis | Premier endpoint métier (E1) | En E0, seuls `/health` et `/ready` existent |
   | axe-core sur les composants | Premiers écrans (E4.7) | Aucun composant d'interface en E0 |
   | `e2e.yml` (Playwright P1–P12) | E4 | Aucun parcours avant E4 ; `make e2e` le signale |
   | Trivy (dépendances et images), échec sur une vulnérabilité élevée ou critique corrigeable | Tâche de durcissement des images, au plus tard E15 (`release.yml`) | Voir ci-dessous |
   | SBOM, signature cosign, publication | `release.yml`, E15 (DEP-03, DEP-15, DEP-16) | Aucune version publiée en E0 |

4. **Trivy** : analyse locale du 01/12/2026 (Trivy 0.77, `--ignore-unfixed`, HIGH et CRITICAL) : `kimoko-backend` 6 élevées (paquets Debian de `python:3.12-slim-bookworm`), `kimoko-web` 84 élevées et 8 critiques (Alpine 3.23.3 de `nginx:1.28-alpine`), `kimoko-portal` 12 élevées et 1 critique (le `npm` embarqué par `node:22-slim` et un postcss antérieur à l'override). Rendre ces images propres exige de rafraîchir les empreintes de base, de mettre à jour les paquets système à la construction et de retirer `npm` de l'image finale du portail. Activer Trivy en mode non bloquant donnerait une fausse garantie : l'étape entre dans la CI quand elle peut bloquer.
5. **`Dockerfile.ingest` autonome** : il reprend la construction de `backend/Dockerfile` à partir des mêmes images Python et uv épinglées, au lieu de `FROM kimoko-backend:<version>`. Une étiquette locale est une référence mutable, refusée par `tests/security/test_compose_isolation.py`. Le contenu reste « image backend + outils documentaires » (§4) ; les deux fichiers sont à garder alignés.
6. **Correctifs de dépendances du front** pour que `pnpm audit --audit-level high` passe : vitest `^3` → `^5` (vitest 3 tire tinypool < 2.1.2, deux alertes critiques) ; override `postcss: ^8.5.18` dans `pnpm-workspace.yaml` (Next 15 épingle 8.4.31, deux alertes élevées), à retirer dès que Next livre un postcss corrigé.
7. **Contrats OpenAPI** : `kimoko openapi --output DIR` construit les deux applications autour d'un moteur jamais connecté et écrit `contracts/openapi-{private,public}.json`. `tests/contract/test_openapi_snapshot.py` échoue si le snapshot n'est pas à jour, ce qui couvre l'étape « snapshot OpenAPI » de §14.1 dans `make test`.

## Options écartées

| Option | Raison |
|---|---|
| Cibles `make images` / `make openapi` conditionnelles (sauter ce qui manque) | La CI serait verte sans rien vérifier ; les squelettes réels coûtent peu |
| Trivy non bloquant dès E0 | Fausse garantie, contraire à §4 (« vulnérabilité critique ou élevée corrigeable → échec ») |
| Passer à Next 16 pour corriger postcss | Change un choix de la stack (`CLAUDE.md` §5, Next.js 15) : exige un ADR dédié |
| `pnpm audit --prod` pour écarter vitest | Masque une alerte critique sur l'outillage qui exécute du code en CI |

## Conséquences (code, données, migration, réversibilité)

- Si cet ADR est accepté, `DEPLOYMENT.md` §14.1 gagne la ligne `images.yml` et la mention des étapes reportées, et §4 précise que `Dockerfile.ingest` est autonome.
- Les tâches E1 (Schemathesis), E4 (`e2e.yml`, axe-core) et la tâche de durcissement des images (Trivy) doivent ajouter leur étape à la CI ; la ROADMAP peut les citer explicitement.
- Aucune donnée ni migration touchée. Réversible : chaque étape reportée s'ajoute sans défaire les autres.
