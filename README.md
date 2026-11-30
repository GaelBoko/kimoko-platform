# Kimoko

> **Kimoko commence par la source et se poursuit par la conversation.**

Kimoko est une plateforme de mémoire, de recherche et de connaissances qui permet de préserver les archives, de publier les contenus autorisés, de relier les savoirs dispersés et de s'immerger dans les sources pour comprendre, confronter et faire émerger de nouvelles idées documentées.

La phase 1 (MVP pilote) est le **noyau** : archiver un patrimoine documentaire page par page, sceller chaque page archivée (figée, empreinte SHA-256, horodatage, journal chaîné), publier uniquement ce que l'auteur autorise sur un portail public partagé et physiquement séparé, et retrouver chaque page par la recherche plein texte, y compris sur le terrain en connexion faible.

Vision, membres, parcours et périmètre : [`docs/PRODUCT.md`](docs/PRODUCT.md).

## État du dépôt

Le dépôt contient pour l'instant le **Pack Claude Code** : la documentation qui sert de spécification, les règles de travail et les skills. Le code, le `Makefile`, la configuration Docker Compose et la CI sont créés par l'epic **E0** de [`docs/ROADMAP.md`](docs/ROADMAP.md). Les commandes ci-dessous fonctionneront à l'issue d'E0.

## Stack

Python 3.12 (FastAPI, SQLAlchemy 2, Alembic, Procrastinate) · TypeScript (React 18 + Vite pour l'application privée, Next.js 15 pour le portail public) · PostgreSQL 16 · MinIO (S3, Object Lock) · Keycloak · OpenBao · Docker Compose. Uniquement des briques open source, hébergeables sur site. Détail et justification : [`CLAUDE.md`](CLAUDE.md) §5 et [ADR 0002](docs/adr/0002-stack.md).

## Démarrage rapide (après E0)

Prérequis : Docker et Docker Compose récents, `make`, [`uv`](https://docs.astral.sh/uv/), Node.js 22 et `pnpm`. Rien d'autre à installer : PostgreSQL, MinIO, Keycloak, OpenBao et ClamAV tournent en conteneurs.

```bash
cp infra/compose/.env.example infra/compose/.env   # valeurs factices de développement
make dev        # démarre la stack de développement
make migrate    # migrations des bases privée et publique
make seed       # données factices (deux organisations, tous les rôles)
make test       # tests back-end et front-end
make ci         # ce que la CI exécute : lint, tests, migrations up/down, build
```

Liste complète des commandes : [`CLAUDE.md`](CLAUDE.md) §8. Comptes de développement : `infra/compose/README.md` (créé en E0.2).

## Organisation du dépôt

```
kimoko-platform/
├── CLAUDE.md          # règles de travail de Claude Code (lu à chaque session)
├── README.md          # ce fichier
├── .claude/           # settings.json (permissions partagées) et skills/
├── docs/              # PRODUCT, ARCHITECTURE, DOMAIN_MODEL, DATABASE_DESIGN, API_SPECIFICATION,
│                      # SECURITY_MODEL, DEPLOYMENT, ROADMAP, glossary, adr/, runbooks/
├── backend/           # API privée, API publique, workers (Python)          — créé en E0
├── frontend/          # PWA privée, portail public, paquets partagés (TS)    — créé en E0
└── infra/             # Docker Compose, Caddy, Keycloak, MinIO, PostgreSQL…   — complété en E0
```

Arborescence de référence : [`CLAUDE.md`](CLAUDE.md) §6.

## Documentation

| Document | Contenu |
|---|---|
| [`docs/PRODUCT.md`](docs/PRODUCT.md) | Vision, membres, parcours, périmètre de la phase 1 et hors périmètre |
| [`CLAUDE.md`](CLAUDE.md) | Règles non négociables, conventions, commandes, workflow, définition de « terminé » |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Composants, zones privée et publique, modules, flux |
| [`docs/DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md) | Entités, machines à états, règles R1–R21 |
| [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) | Schémas, contraintes, triggers, RLS, migrations |
| [`docs/API_SPECIFICATION.md`](docs/API_SPECIFICATION.md) | Contrats d'API privée et publique, OAI-PMH |
| [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) | Rôles, permissions, isolation, chiffrement, journal, données personnelles |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Environnements, configuration, sauvegardes, supervision |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Epics et tâches avec critères d'acceptation |
| [`docs/glossary.md`](docs/glossary.md) | Glossaire officiel (termes d'interface et noms techniques) |
| [`docs/adr/`](docs/adr/README.md) | Décisions d'architecture |
| [`docs/runbooks/`](docs/runbooks/README.md) | Procédures d'exploitation |

## Travailler avec Claude Code

1. Claude Code lit `CLAUDE.md` à chaque session ; les procédures répétitives sont des skills (`/realiser-tache-roadmap`, `/ajouter-endpoint-api`, `/ecrire-migration`…, liste dans `CLAUDE.md` §2.4).
2. Une tâche de la roadmap = une branche = une PR, relue par une personne avant la suivante.
3. `.claude/settings.json` fixe les permissions partagées : les commandes de développement (`make`, `uv run pytest`, `pnpm`, git local) sont autorisées ; ajout de dépendance, destruction de volumes, `git reset`, accès réseau et commandes `kimoko` demandent une confirmation ; `git push`, `gh`, les commandes vers la production, les sauvegardes, les secrets et l'édition des fichiers générés sont refusés. Les réglages personnels vont dans `.claude/settings.local.json` (ignoré par git).

Premier prompt type :

```
Lis CLAUDE.md puis docs/ROADMAP.md. Réalise uniquement la tâche E0.1.
Présente d'abord un plan (fichiers, commandes, critères d'acceptation, hypothèses)
et attends ma validation avant d'écrire du code. Implémente ensuite par petits commits,
lance `make ci` et fais un rapport. Ne passe pas à la tâche suivante sans mon accord.
```

## Règles essentielles

- Une page archivée ne change plus jamais ; une erreur se corrige par une page d'erratum.
- Rien n'est public par défaut ; seul l'archivé peut être publié, et seulement ce que l'auteur autorise.
- Isolation stricte entre organisations ; les droits s'appliquent avant toute recherche, tout affichage et tout traitement.
- L'IA propose, ne valide jamais.
- Aucun secret, aucune donnée réelle du pilote dans le dépôt : `.env.example` seulement.

Liste complète : `CLAUDE.md` §3 et §14.
