# 0002 — Stack technique : Python 3.12 (FastAPI) et TypeScript (React)

- Statut : accepté (décision ✅ de Gael du 30/11/2026, qui valide l'hypothèse H-14)
- Date : 30/11/2026
- Tâche : E0.5
- Règles concernées : H-14, H-15, H-16 ; contraintes ✅ du document global §1.7 et §2.8

## Contexte

Le document global impose des contraintes ✅ : briques open source uniquement, hébergeables sur site ou chez un hébergeur du pays ; PostgreSQL ; stockage objet compatible S3 (MinIO) ; OCR Tesseract ou PaddleOCR ; transcription Whisper ; application unique découpée en modules ; application web progressive pour la connexion faible ; pas de Kafka ni de Kubernetes en phase 1 ; pas de DevExpress XAF.

L'essentiel de la valeur métier (OCR, transcription, extraction d'entités, embeddings, PDF/A, détection de données personnelles, IA locale) vit dans l'écosystème Python. La question du langage du socle était ouverte (document global §7.2) ; elle a été tranchée le 30/11/2026.

## Décision

| Couche | Choix |
|---|---|
| Serveur | Python 3.12, FastAPI + Pydantic v2, SQLAlchemy 2 (async) + Alembic, `uv` |
| Base | PostgreSQL 16 (`pgcrypto`, `unaccent`, `pg_trgm`, `btree_gist` ; `pgvector` en phase 2) |
| Recherche | PostgreSQL FTS (`french` + `unaccent`) derrière l'interface `SearchBackend` |
| Tâches | Procrastinate sur PostgreSQL (pas de Redis, pas de Celery) |
| Stockage objet | MinIO (S3) + Object Lock |
| Identité / clés | Keycloak (OIDC + PKCE) ; OpenBao (transit), `LocalKeyProvider` accepté en pilote |
| Traitements documentaires | LibreOffice headless, OCRmyPDF/Tesseract, veraPDF, WeasyPrint, Pillow/pyvips, ffmpeg, faster-whisper, ClamAV, exiftool, qpdf, mat2, Presidio + spaCy |
| Front privé | React 18 + TypeScript + Vite, TanStack Router/Query, vite-plugin-pwa, Dexie |
| Portail public | Next.js 15 (App Router, rendu serveur) |
| UI | Tailwind CSS + shadcn/ui (Radix), react-i18next, TipTap, PDF.js, OpenSeadragon |
| Exploitation | Docker Compose, Caddy, OpenTelemetry + Prometheus + Grafana + Loki, pgBackRest + restic |
| Outillage | ruff, mypy `--strict`, pytest, Hypothesis, Testcontainers, import-linter ; pnpm, ESLint, Prettier, Vitest, Playwright, openapi-typescript ; GitHub Actions |

Les modules s'appellent `kimoko.modules.<module>`. Détail des versions et justifications : `CLAUDE.md` §5, `docs/dossier-technique.md` §3.

## Options écartées

| Option | Raison |
|---|---|
| .NET (ASP.NET Core) | OCR, IA, NLP et PDF/A imposeraient un second service Python : deux langages serveur pour une petite équipe. Aucune solution `.sln` ni namespace `Kimoko.Xxx` n'est créé. |
| Microservices dès le départ | Contraire à la décision ✅ « application unique découpée en modules » ; coût d'exploitation injustifié pour le pilote. |
| Elasticsearch | Licence non open source au sens strict selon les versions ; OpenSearch est la cible si PostgreSQL FTS ne suffit plus. |
| Redis + Celery | Infrastructure supplémentaire ; Procrastinate partage la transaction PostgreSQL (cohérence avec l'outbox). |
| Une seule application front pour le privé et le public | Le portail doit être indexable et ne jamais embarquer de code ni de configuration de l'espace privé (INV-3). |
| DevExpress XAF | Exclu ✅ (non open source). |

## Conséquences (code, données, migration, réversibilité)

- Toute nouvelle dépendance doit être open source, maintenue et nécessaire ; un ajout ou un remplacement d'un élément du tableau exige un nouvel ADR (`CLAUDE.md` §5).
- Aucun service d'infrastructure supplémentaire (Redis, Kafka, Elasticsearch…) sans ADR accepté.
- Les interfaces `SearchBackend`, `OcrEngine`, `KeyProvider`, `TimestampAuthority` isolent les choix susceptibles d'évoluer ; les remplacer ne touche pas le domaine.
- Réversibilité : faible pour le langage serveur (choix structurant), bonne pour les briques derrière une interface.
