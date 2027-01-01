# ARCHITECTURE.md — Architecture de Kimoko

> **Pack Claude Code**, fichier 2/8 · **Version** 1.0 — 30/11/2026 · **Emplacement** : `docs/ARCHITECTURE.md`
> **Dérivé de** : `docs/dossier-technique.md` (§3, §4, §8, §9, §11.3, §13). Règles de travail : `CLAUDE.md`.
> **Lire avant de** : créer un module, ajouter une dépendance entre modules, une tâche asynchrone, un événement de domaine, un conteneur, un bucket, ou toucher à la frontière privée/publique.

Ce document décrit **comment le système est découpé et comment ses parties communiquent**. Il ne décrit ni les règles métier (→ `DOMAIN_MODEL.md`), ni les tables (→ `DATABASE_DESIGN.md`), ni les endpoints (→ `API_SPECIFICATION.md`), ni le détail des droits et du chiffrement (→ `SECURITY_MODEL.md`), ni l'exploitation (→ `DEPLOYMENT.md`).

**Marqueurs** : ✅ décision de Gael · 🟡 H-xx hypothèse du dossier technique · 🔷 ARCH-xx précision apportée par ce document là où le dossier technique ne tranchait pas (à reporter dans un ADR au moment de l'implémentation, comme les H-xx).

---

## Sommaire

1. [Moteurs de l'architecture](#1-moteurs-de-larchitecture)
2. [Vue de contexte](#2-vue-de-contexte)
3. [Vue des conteneurs : deux zones, une passerelle](#3-vue-des-conteneurs--deux-zones-une-passerelle)
4. [Monolithe modulaire : catalogue des modules](#4-monolithe-modulaire--catalogue-des-modules)
5. [Dépendances entre modules et contrats vérifiés](#5-dépendances-entre-modules-et-contrats-vérifiés)
6. [Structure interne d'un module](#6-structure-interne-dun-module)
7. [Le socle `core`](#7-le-socle-core)
8. [Cycle de vie d'une requête HTTP](#8-cycle-de-vie-dune-requête-http)
9. [Transactions, cohérence et outbox](#9-transactions-cohérence-et-outbox)
10. [Tâches asynchrones](#10-tâches-asynchrones)
11. [Événements de domaine](#11-événements-de-domaine)
12. [Flux principaux](#12-flux-principaux)
13. [Stockage objet](#13-stockage-objet)
14. [Recherche](#14-recherche)
15. [Zone publique](#15-zone-publique)
16. [Front-end](#16-front-end)
17. [Points d'extension (interfaces remplaçables)](#17-points-dextension-interfaces-remplaçables)
18. [Préparation des phases 2 à 4](#18-préparation-des-phases-2-à-4)
19. [Observabilité et gestion des erreurs](#19-observabilité-et-gestion-des-erreurs)
20. [Fonctions de contrôle de l'architecture](#20-fonctions-de-contrôle-de-larchitecture)
21. [Décisions d'architecture (ADR)](#21-décisions-darchitecture-adr)
22. [Correspondance epics → composants](#22-correspondance-epics--composants)

---

## 1. Moteurs de l'architecture

### 1.1 Contraintes imposées ✅

- Logiciels **open source** uniquement, hébergeables **sur site** ou chez un hébergeur du pays.
- **Application unique découpée en modules** (pas de microservices).
- PostgreSQL ; stockage objet S3 (MinIO) ; OCR Tesseract (PaddleOCR possible) ; Whisper.
- **Pas de Kafka ni de Kubernetes en phase 1** ; file de tâches simple pour le pilote.
- PWA utilisable en connexion faible et hors connexion.
- Portail public **partagé** entre organisations, séparé de l'espace privé.

### 1.2 Attributs de qualité, par priorité

| Priorité | Attribut | Ce que cela impose à l'architecture |
|---|---|---|
| 1 | **Intégrité et preuve** | Immutabilité garantie à deux niveaux (application + base / stockage WORM), empreintes sur le clair, journal chaîné, export vérifiable hors plateforme |
| 2 | **Confidentialité, isolation** | RLS par organisation, zone publique physiquement séparée, une seule passerelle d'écriture vers le public, droits appliqués dans la requête SQL |
| 3 | **Traçabilité de la connaissance** | Statut, origine, validation portés par les données et affichés par des composants uniques |
| 4 | **Résilience terrain** | PWA hors connexion, téléversement repris, idempotence de toutes les actions rejouables |
| 5 | **Évolutivité maîtrisée** | Interfaces remplaçables (recherche, OCR, clés, IA, horodatage) ; outbox prête à être branchée sur un bus plus tard ; frontières de modules des phases 2–4 figées dès la phase 1 |
| 6 | Simplicité d'exploitation | Une seule base PostgreSQL (deux bases logiques), une file de tâches dans PostgreSQL, Docker Compose |

### 1.3 Dimensionnement de référence (pilote)

≈ 10 000 pages, 50 utilisateurs, quelques organisations ; un serveur (8 vCPU, 32 Go, 2 To SSD) + un site secondaire de sauvegarde. Les tests de charge visent ×3 (30 000 pages, 150 utilisateurs). Toute décision qui ne tient qu'au-delà de ce volume est hors périmètre de la phase 1.

---

## 2. Vue de contexte

```mermaid
flowchart LR
  AUT[Auteurs, contributeurs invités,<br/>archivistes, administrateurs<br/>d'organisation]
  VIS[Visiteurs du portail<br/>avec ou sans compte]
  HAR[Moissonneurs OAI-PMH,<br/>moteurs de recherche]
  OPS[Supervision centrale,<br/>exploitant technique]
  IDP[Fournisseurs d'identité<br/>des établissements<br/>SAML / OIDC]
  MAIL[Serveur de messagerie<br/>SMTP]
  TSA[Autorité d'horodatage<br/>RFC 3161 — phase 2]
  LLM[Fournisseur IA distant<br/>optionnel — phase 2]

  SYS((Kimoko))

  AUT -- app web privée PWA --> SYS
  VIS -- portail public --> SYS
  HAR -- /oai, /public/v1 --> SYS
  OPS -- administration, supervision --> SYS
  SYS -- fédération --> IDP
  SYS -- invitations, notifications --> MAIL
  SYS -. ancrage du journal .-> TSA
  SYS -. seulement si l'organisation l'autorise .-> LLM
```

Aucun système externe n'est requis pour le fonctionnement de la phase 1 en dehors de la messagerie (et des fournisseurs d'identité des établissements s'ils se fédèrent). Les conteneurs de traitement n'ont **aucun accès réseau sortant**.

---

## 3. Vue des conteneurs : deux zones, une passerelle

### 3.1 Diagramme

```mermaid
flowchart LR
  subgraph Clients
    W[App web privée<br/>React PWA]
    P[Portail public<br/>Next.js SSR]
    H[Moissonneurs / API publique]
  end

  RP[proxy<br/>Caddy, TLS]

  subgraph Prive["Zone privée — réseau private"]
    API[api<br/>FastAPI, monolithe modulaire]
    WD[worker-default<br/>files default, outbox, fixity]
    WI[worker-ingest<br/>file ingest<br/>sans réseau sortant]
    KC[keycloak]
    KMS[openbao]
    AV[clamav]
    DB[(postgres<br/>kimoko_private)]
    S3P[(minio<br/>working, archive,<br/>derivatives)]
  end

  subgraph Passerelle["Passerelle — réseaux private + public"]
    WP[worker-publisher<br/>file publication]
  end

  subgraph Public["Zone publique — réseau public"]
    PAPI[public-api<br/>FastAPI lecture seule]
    DBP[(postgres<br/>kimoko_public, schéma pub)]
    S3U[(minio<br/>bucket public)]
  end

  W --> RP --> API
  P --> RP --> PAPI
  H --> RP
  API --> DB & S3P & KC & KMS
  WD --> DB & S3P & KMS
  WI --> DB & S3P & AV & KMS
  WP --> DB & S3P & KMS
  WP == "seule écriture" ==> DBP & S3U
  PAPI -- lecture seule --> DBP & S3U
```

### 3.2 Inventaire des processus

Tous les processus Python partagent **une seule base de code** (`backend/`) et deux images (`kimoko-backend`, `kimoko-backend-ingest`) ; seul le point d'entrée change (`kimoko <commande>`).

| Conteneur | Point d'entrée | Rôle | Réseaux |
|---|---|---|---|
| `proxy` | Caddy | TLS, en-têtes de sécurité, routage, limitation de débit, purge de cache | edge |
| `api` | `kimoko api` (`main_api.py`) | API privée `/api/v1` | edge, private |
| `worker-default` | `kimoko worker --queue default,outbox,fixity` | Distribution de l'outbox, tâches générales, tâches planifiées, intégrité | private |
| `worker-ingest` | `kimoko worker --queue ingest` (image `-ingest`) | Antivirus des téléversements, conversion, OCR, transcription, dérivés | private, **sans sortie** |
| `worker-publisher` | `kimoko worker --queue publication` | Contrôles de publication, génération de la copie publique, écriture dans la zone publique | private, public |
| `public-api` | `kimoko public-api` (`main_public_api.py`) | `/public/v1` et `/oai`, lecture seule | edge, public |
| `portal` | Next.js | Portail public (SSR), n'appelle que `public-api` | edge |
| `web` | Nginx statique | Fichiers de la PWA | edge |
| `postgres` | PostgreSQL 16 | Bases `kimoko_private` et `kimoko_public` (même instance en pilote) | private, public |
| `minio` | MinIO | Buckets `working`, `archive`, `derivatives`, `public` | private, public |
| `keycloak` | Keycloak | Identité OIDC | edge, private |
| `openbao` | OpenBao | Clés (moteur *transit*) | private |
| `clamav` | clamd | Antivirus | private |
| `migrate` | `alembic upgrade head` (exécution unique) | Migrations avant démarrage de l'API | private, public |

Routage du proxy : `app.<domaine>` → `web` ; `/api/*` → `api` ; `/public/v1/*` et `/oai` → `public-api` ; `/` → `portal`. Le détail des conteneurs, volumes et variables est dans `DEPLOYMENT.md`.

### 3.3 Matrice des accès (principe du moindre privilège)

| Processus | `kimoko_private` | `kimoko_public` | `working` / `derivatives` | `archive` | `public` | OpenBao |
|---|---|---|---|---|---|---|
| `api` | `app_rw` (RLS) | **aucun** | lecture / écriture | lecture + écriture à l'archivage | **aucun** | unwrap / generate |
| `worker-default` | `app_rw` (RLS) | **aucun** | lecture / écriture | lecture | **aucun** | unwrap |
| `worker-ingest` | `app_rw` (RLS) | **aucun** | lecture / écriture | lecture | **aucun** | unwrap |
| `worker-publisher` | `app_rw` (RLS) | `publisher_writer` | lecture | lecture | lecture / écriture | unwrap |
| `public-api` | **aucun** (aucune variable) | `public_reader` (SELECT ; INSERT sur `pub.incoming_report` seulement, ARCH-07) | **aucun** | **aucun** | lecture | **aucun** |
| `migrate` | `app_owner` | `app_owner` | — | — | — | — |

Règles :

- Les identifiants de la zone publique en écriture (`publisher_writer`, clé MinIO du bucket `public`) ne sont **injectés que dans `worker-publisher`**. Le code de `publication/publisher/` lève une erreur au démarrage s'il ne les trouve pas ; aucun autre processus ne peut ouvrir de session vers `kimoko_public` en écriture.
- `public-api` ne reçoit **aucune** variable de connexion privée ; un test de configuration le vérifie sur `docker-compose*.yml` et `.env.example`.
- Aucun processus applicatif n'a `BYPASSRLS` ni `s3:BypassGovernanceRetention`. Le seul compte doté du contournement de rétention est réservé à `storage.orphan_sweep` (objets jamais référencés, §13.4).

### 3.4 Isolation en pilote

Une seule instance PostgreSQL et une seule instance MinIO hébergent les deux zones. L'isolation repose alors sur : rôles PostgreSQL distincts **sans droits croisés**, bases distinctes, clés MinIO distinctes avec politiques de bucket strictes, réseaux Docker distincts. Après le pilote, instances séparées recommandées (`DEPLOYMENT.md`).

---

## 4. Monolithe modulaire : catalogue des modules

Chemin : `backend/src/kimoko/modules/<module>/`. La colonne « Possède » indique les tables dont le module est **seul propriétaire** : aucun autre module ne les lit ni ne les écrit directement (il passe par la façade `api.py`).

| Module | Phase | Responsabilité | Possède (tables principales) | Expose (façade) | Consomme (événements) |
|---|---|---|---|---|---|
| `identity` | 1 | Utilisateurs, organisations, adhésions, rôles, invitations, provisionnement juste à temps | `organization`, `app_user`, `role`, `membership`, `membership_role`, `platform_role`, `document_member` | Résolution de l'utilisateur et de ses rôles, gestion des membres | — |
| `storage` | 1 | Objets, empreintes, chiffrement d'enveloppe, clés de page, intégrité, réplication | `file_object`, `page_key`, `fixity_check`¹ | `ObjectStore`, `Envelope`, `KeyProvider`, URL présignées, vérification d'empreinte | `PageWithdrawn` (effacement cryptographique) |
| `provenance` | 1 | Sources, types de source, statuts, origine, niveaux de validation et transitions, consentements | `source_type`, `source`, `block_source`, `consent`, `status_change`, `validation_transition_rule` | Changement de statut / validation contrôlé, vérification des consentements | — |
| `documents` | 1 | Documents, pages et blocs **en construction**, réordonnancement, invités | `document`, `page`, `block` (écriture des brouillons) | Lecture des documents et pages, édition des brouillons | `PageArchived` (rafraîchir l'état dérivé du document) |
| `archiving` | 1 | Aperçu et archivage d'une page, scellement du document, import, erratum, retrait exceptionnel | `page_seal`, `page_withdrawal`, `imported_file`, `import_page_preview` | `PageArchiveService`, `DocumentSealService`, `ImportService`, `ErratumService`, `PageWithdrawalService` | `ImportConverted` |
| `ingestion` | 1 | Antivirus, conversion, OCR, transcription, dérivés | `page_text` (moteur et version d'outil dans ses colonnes) | Lancement et état des traitements | `UploadCompleted`, `ImportUploaded`, `PageArchived` |
| `search` | 1 | Recherche privée plein texte (puis hybride en phase 2) | index et vues de recherche privés | `SearchBackend` | `PageTextUpdated` |
| `publication` | 1 | Demandes, autorisations, contrôles, copie publique, publisher, retrait, expiration, suspension, signalements | `publication_request`, `publication_scope_item`, `publication_authorization`, `publication_policy`, `publication_check_run`, `publication_check_result`, `publication`, `publication_page`, `public_representation`, `publication_history`, `publication_report` ; **seul écrivain** du schéma `pub` | Cycle de publication | `PageArchived`, `DocumentSealed`, `PageWithdrawn`, `ConsentRevoked`, `PublicationAuthorized`, `PublicationWithdrawn` |
| `admin` | 1 | Journal (consultation), intégrité, registre des traitements, supervision, file des signalements | `processing_register`, `audit_verification` (le journal appartient à `core.audit`) | Vues d'administration et de supervision | `FixityFailed` |
| `knowledge` | 2 | Passages, entités, relations, fiches, file de validation | réservées (`passage`, `passage_embedding`, `entity`, `entity_mention`, `passage_relation`, …) | — | `PageArchived` |
| `ai` | 2 | Couche IA unique : passerelle, fournisseurs, prompts, traces, quotas | réservées (`ai_trace`, …) | `AiGateway` | — |
| `immersion` | 2 | Immersion individuelle (puis collaborative en phase 3) | réservées | — | — |
| `laboratory` | 2–3 | Espace Laboratoire : laboratoire d'idées (manuel en phase 2, assisté en phase 3) | réservées (`research_idea`, …) | — | — |
| `transmission` | 3 | Espace Transmission : parcours pédagogiques | réservées | — | — |
| `watch` | 3 | Veille, connecteurs externes (H-04) | réservées (`external_source_connector`, …) | — | `PageArchived`, `PublicationPublished` |
| `discovery`, `decision` | 4 | Découverte de l'inconnu, aide à la décision | réservées | — | — |

¹ `fixity_check` est décrite au §8.3 du dossier technique mais absente de son DDL : elle sera définie dans `DATABASE_DESIGN.md`.

Hors modules :

| Paquet | Rôle |
|---|---|
| `kimoko.core` | Socle transverse (§7). Ne dépend d'aucun module. |
| `kimoko.public_api` | Service public séparé : ses propres modèles du schéma `pub`, ses routeurs, ses schémas. N'importe **que** `core.config`, `core.errors`, `core.ids`, `core.clock`. |
| `kimoko.cli`, `main_api.py`, `main_public_api.py`, `worker.py` | Points d'entrée ; assemblent les routeurs et les tâches des modules. `main_public_api.py` injecte aussi dans `public_api` ce qu'il n'a pas le droit d'importer (sessions, curseurs, gestionnaires d'erreurs, limitation de débit). |

🔷 **ARCH-01** — Les tables `page` et `block` sont **créées** par `documents` (brouillons), mais la **transition vers `archived`** et l'écriture de `page_seal` appartiennent à `archiving`. Pour éviter que deux modules écrivent la même table, `documents` expose dans sa façade une opération interne réservée (`mark_page_archived(...)`) appelée uniquement par `archiving` dans la même transaction ; `check_module_boundaries.py` vérifie qu'aucun autre module ne l'appelle.

---

## 5. Dépendances entre modules et contrats vérifiés

### 5.1 Graphe des dépendances autorisées

```mermaid
flowchart TB
  core[core]
  ai[ai — ph.2]
  identity[identity]
  storage[storage]
  provenance[provenance]
  documents[documents]
  archiving[archiving]
  ingestion[ingestion]
  search[search]
  publication[publication]
  knowledge[knowledge — ph.2]
  admin[admin]
  immersion[immersion — ph.2]
  laboratory[laboratory — ph.2-3]
  transmission[transmission — ph.3]
  watch[watch — ph.3]
  public_api[public_api — service séparé]

  ai --> core
  identity --> core
  storage --> core
  provenance --> core
  documents --> identity & storage & provenance
  archiving --> identity & documents & storage & provenance
  ingestion --> identity & storage & documents
  search --> identity & documents
  publication --> identity & archiving & provenance & storage & documents & ingestion
  knowledge --> archiving & provenance & ai
  admin --> identity & storage & publication & documents & archiving
  immersion --> knowledge & search & ai
  laboratory --> immersion & provenance
  transmission --> knowledge & ai
  watch --> search & knowledge
  public_api -. "core.config, core.errors, core.ids, core.clock seulement" .-> core
```

Une flèche « A → B » signifie « A peut importer la façade de B ». Toute dépendance absente de ce graphe est interdite ; l'ajouter exige un ADR.

### 5.2 Couches (`import-linter`, contrat `layers`)

```
kimoko.modules.laboratory | kimoko.modules.transmission | kimoko.modules.watch
kimoko.modules.immersion
kimoko.modules.admin
kimoko.modules.knowledge | kimoko.modules.publication | kimoko.modules.search
kimoko.modules.archiving | kimoko.modules.ingestion
kimoko.modules.documents
kimoko.modules.provenance | kimoko.modules.storage | kimoko.modules.identity
kimoko.modules.ai
kimoko.core
```

Une couche n'importe que des couches inférieures. Les modules d'une même ligne sont **indépendants** entre eux (pas d'import croisé) : s'ils doivent réagir l'un à l'autre, ils passent par un événement.

### 5.3 Contrats automatiques

| Contrat | Outil | Règle |
|---|---|---|
| `public-api-isolation` | import-linter (`forbidden`) | `kimoko.public_api` et `kimoko.main_public_api` n'importent jamais `kimoko.modules` |
| `layers` | import-linter (`layers`) | Ordre du §5.2 |
| `facade-only` | `backend/scripts/check_module_boundaries.py` (AST) | Tout import `kimoko.modules.<x>.<y>` depuis un module ≠ `<x>` exige `<y> == "api"` |
| `domain-purity` | `check_module_boundaries.py` | `modules/*/domain/` n'importe ni `sqlalchemy`, ni `fastapi`, ni `aioboto3`, ni `procrastinate`, ni `httpx`, ni `kimoko.core.db` |
| `orm-confinement` | `check_module_boundaries.py` | `models.py` d'un module n'est importé que par ses `repositories/` et par `migrations/` |
| `publisher-only` | `check_module_boundaries.py` | Seul `modules/publication/publisher/` importe la fabrique de session `kimoko_public` en écriture et le client du bucket `public` |
| `portal-isolation` | ESLint `no-restricted-imports` | `apps/portal` n'importe jamais `packages/api-private` |

Ces contrats s'exécutent en pre-commit et en CI (`make lint`). Une violation bloque la fusion.

---

## 6. Structure interne d'un module

### 6.1 Arborescence type (hexagonale légère)

```
modules/<nom>/
  __init__.py
  api.py            # façade publique : services et DTO exposés aux autres modules
  router.py         # endpoints FastAPI ; aucune règle métier, aucune vérification de droits
  domain/           # entités, objets-valeurs, machines à états, règles : pur, sans E/S
  services/         # cas d'usage : orchestrent domaine + dépôts + droits + journal + outbox
  repositories/     # accès base : seul endroit qui connaît les tables et le SQL
  models.py         # modèles ORM SQLAlchemy (privés au module)
  schemas.py        # schémas Pydantic des requêtes / réponses HTTP
  tasks.py          # tâches Procrastinate du module
  handlers.py       # abonnements aux événements de domaine (appelés par le dispatcher)
  policies.py       # règles d'autorisation du module, enregistrées auprès de AccessPolicy
  README.md         # une page : responsabilité, façade, événements émis et consommés
```

🔷 **ARCH-02** — `handlers.py` regroupe les réactions aux événements (le dossier technique les mettait dans `tasks.py`). Un handler est une tâche Procrastinate déclarée dans la file adaptée ; le séparer rend visible la liste des abonnements d'un module.

### 6.2 Sens des dépendances à l'intérieur d'un module

```mermaid
flowchart LR
  router --> services
  api --> services
  services --> domain
  services --> repositories
  services --> policies
  repositories --> models
  tasks --> services
  handlers --> services
```

- `domain/` ne dépend de rien d'autre que de la bibliothèque standard, de Pydantic/dataclasses et de `core.ids`, `core.clock` (injectés), `core.errors`.
- Les services reçoivent leurs dépendances (dépôts, `UnitOfWork`, `AccessPolicy`, `AuditLog`, `Outbox`, horloge, fournisseurs d'interfaces) **par injection** ; aucun service n'instancie lui-même un client réseau.
- Les services renvoient des **DTO Pydantic** ou des **dataclasses de domaine**, jamais des objets ORM.

### 6.3 Façade `api.py`

- Contient uniquement : les classes de service exposées, les DTO d'entrée et de sortie, les exceptions métier propres au module.
- Est **stable** : toute modification incompatible d'une façade est traitée comme un changement de contrat (mise à jour des modules appelants dans la même PR).
- Ne réexporte jamais un modèle ORM ni un dépôt.

---

## 7. Le socle `core`

| Composant | Responsabilité | Utilisé par |
|---|---|---|
| `core.config` | Paramètres (Pydantic Settings), lecture des secrets `*_FILE`, une classe de configuration par processus (`ApiSettings`, `WorkerSettings`, `PublisherSettings`, `PublicApiSettings`, `MigrateSettings`) ; variables propres à une file facultatives dans `WorkerSettings`, exigées au démarrage par la file (ADR 0011) | Tous |
| `core.db` | Moteurs SQLAlchemy asynchrones, `UnitOfWork` (une transaction par requête ou par tâche), `SET LOCAL app.current_org_id` / `app.current_user_id` | Dépôts, services |
| `core.tenancy` | `TenantContext` (organisation active, utilisateur, rôles, contexte d'acteur système pour les tâches) ; erreur si absent | Services, `AccessPolicy` |
| `core.security` | Validation JWT (JWKS, `aud`, `exp`), `AccessPolicy.require()` / `filter_query()`, registre des politiques des modules, signature HMAC des jetons d'action (ex. `archive_token`) | Services |
| `core.audit` | `AuditLog.append(uow, actor, operation, object_type, object_id, details)` : même transaction (celle du `UnitOfWork`, dont la portée choisit la chaîne), verrou consultatif par chaîne, chaînage SHA-256 ; acteur `AuditActor.of(context)` ou acteur système ; catalogue `AuditOperation` ; vérification de chaîne | Services, `admin` |
| `core.events` | Classes d'événements (dataclasses figées), `Outbox.add(event)`, dispatcher, registre des abonnements | Services, handlers |
| `core.hashing` | SHA-256 en flux, JSON canonique RFC 8785 | `storage`, `archiving`, `core.audit`, `publication` |
| `core.ids` | UUIDv7 (déterministes en test) | Tous |
| `core.clock` | Horloge injectable ; seule source de l'heure | Tous |
| `core.errors` | Exceptions métier typées → `application/problem+json`, codes stables | Tous |
| `core.i18n` | Catalogues de messages par clés en JSON (`core/locales/fr.json`, `en.json`), mêmes clés que `frontend/packages/i18n`, `fr` par défaut et en repli (ADR 0011) | Routeurs, erreurs |
| `core.pagination` | Curseurs opaques signés | Dépôts, routeurs |
| `core.idempotency` | Stockage et rejeu des réponses par `Idempotency-Key` | Routeurs d'action, synchronisation |
| `core.observability` 🔷 ARCH-03 | Configuration `structlog`, OpenTelemetry, identifiant de corrélation, filtre de journaux qui refuse les champs de contenu | Tous les processus |

`core` n'importe **aucun** module. Tout ce qui est spécifique à un domaine métier en est exclu.

---

## 8. Cycle de vie d'une requête HTTP

### 8.1 API privée

```mermaid
sequenceDiagram
  participant C as Client
  participant MW as Middlewares
  participant D as Dépendances FastAPI
  participant R as router.py
  participant S as Service
  participant UoW as UnitOfWork
  participant DB as kimoko_private

  C->>MW: requête (Bearer, X-Organization-Id, Idempotency-Key?)
  MW->>MW: identifiant de corrélation, limites de taille, en-têtes de sécurité
  MW->>D: authentification
  D->>D: valide le JWT ; charge app_user + adhésions (base) ; vérifie X-Organization-Id
  D->>D: construit TenantContext
  D->>D: Idempotency-Key déjà vue ? → rejoue la réponse stockée
  D->>R: appel du endpoint (schéma Pydantic validé)
  R->>S: appel du cas d'usage (DTO)
  S->>UoW: ouvre la transaction
  UoW->>DB: BEGIN ; SET LOCAL app.current_org_id, app.current_user_id
  S->>S: AccessPolicy.require / filter_query
  S->>S: règles du domaine
  S->>DB: écritures via dépôts
  S->>DB: AuditLog.append ; Outbox.add ; stockage de la réponse idempotente
  UoW->>DB: COMMIT
  S-->>R: DTO
  R-->>C: réponse (ETag le cas échéant) ou problem+json
```

Règles :

- Une requête = **au plus une transaction métier**. Les écritures S3 nécessaires (archivage) se font **avant** le COMMIT ; leur nettoyage en cas d'échec est délégué à `storage.orphan_sweep` (§13.4).
- La réponse idempotente est enregistrée **dans la même transaction** que l'action : un rejeu après coupure renvoie exactement la même réponse.
- Une exception métier annule la transaction ; elle est convertie en `problem+json` par un gestionnaire unique de `core.errors`.
- Ressource absente ou inaccessible → `404 NOT_FOUND`, sans distinction.

### 8.2 Tâches asynchrones

Même schéma sans HTTP : la tâche reçoit `organization_id`, `actor` (utilisateur ou acteur système nommé, ex. `system:publisher`) et ses paramètres ; elle ouvre un `UnitOfWork` avec ce `TenantContext`. Aucune tâche ne s'exécute sans organisation, sauf les tâches de plateforme explicitement listées (§10.3), qui utilisent la chaîne d'audit `platform`.

### 8.3 API publique

Pas d'authentification (sauf compte visiteur pour les fonctions personnelles, via l'API privée). Middlewares : corrélation, limitation de débit, en-têtes de cache (`s-maxage`, clés de purge par publication). Lecture seule sur `kimoko_public` avec `public_reader`. Aucune notion d'organisation active, aucune RLS nécessaire : **tout ce qui est dans `kimoko_public` est public par construction**.

---

## 9. Transactions, cohérence et outbox

### 9.1 Principe

Toute modification métier, son entrée de journal et les événements qu'elle déclenche sont écrits **dans la même transaction PostgreSQL** :

```
BEGIN
  écritures métier (dépôts)
  INSERT audit_log      (core.audit)
  INSERT outbox_event   (core.events)
  INSERT idempotency_key (si requête idempotente)
COMMIT
```

Il n'existe donc jamais d'opération sans journal, ni d'événement pour une opération annulée.

### 9.2 Distribution des événements

```mermaid
sequenceDiagram
  participant S as Service (transaction)
  participant OB as outbox_event
  participant DSP as Dispatcher (worker-default, file outbox)
  participant PQ as Procrastinate (jobs)
  participant H as Handler d'un module

  S->>OB: INSERT (dans la transaction métier) + NOTIFY outbox
  DSP->>OB: SELECT … WHERE dispatched_at IS NULL FOR UPDATE SKIP LOCKED (lot)
  DSP->>PQ: pour chaque abonné : defer(handler, event_id) — même transaction
  DSP->>OB: UPDATE dispatched_at = now()
  PQ->>H: exécute le handler (file de l'abonné)
  H->>H: déjà traité (event_id, handler) ? → fin
  H->>H: traitement dans son propre UnitOfWork + marque l'événement traité
```

- Réveil par `LISTEN/NOTIFY` et, en filet de sécurité, tâche périodique toutes les 2 s.
- La création des jobs Procrastinate et le marquage `dispatched_at` sont dans **la même transaction** (Procrastinate vit dans la même base) : un événement n'est jamais perdu ni distribué deux fois.
- 🔷 **ARCH-04** — Chaque handler est **idempotent** : il enregistre `(event_id, handler_name)` dans une table `processed_event` dans la même transaction que son effet, et ignore un événement déjà traité. La table est à définir dans `DATABASE_DESIGN.md`.
- Ordre : l'outbox ne garantit **pas** d'ordre global. Un handler qui dépend d'un ordre (ex. publication d'une page après son OCR) vérifie l'état courant en base et se replanifie si le prérequis n'est pas prêt.
- Événement en échec après le nombre maximal de tentatives : reste visible dans la supervision (`attempts`, dernière erreur), alerte, rejouable par commande.
- Remplaçabilité : le dispatcher est le seul composant à changer pour publier vers un bus (Kafka) en phase 4.

Mise en œuvre (`core.dispatcher`, E2.3b) :

- **Abonnements** : `core.events.subscribe(Evenement, handler="<module>.<nom>", queue=…)`, appelé à l'import du `handlers.py` d'un module ; ce fichier expose un `Blueprint` Procrastinate nommé `blueprint`, comme le `tasks.py` du module (tâches planifiées ou différées, chargées de la même façon, E2.4b). Le worker charge le `blueprint` de chaque module qui a un `handlers.py` et enregistre **toutes** les tâches dans chaque worker ; chacun n'exécute que les jobs de ses files.
- **Job d'un handler** : arguments `event_id`, `event_type`, `organization_id` (identifiants seulement) ; le handler relit l'événement dans l'outbox (E2.4).
- **Distribution** : lots de 100, `FOR UPDATE SKIP LOCKED`, appel de `procrastinate.procrastinate_defer_jobs_v2` dans la transaction qui pose `dispatched_at` (portée plateforme, sans RLS : DB-03). Chaque événement passe dans un point de sauvegarde : un échec incrémente `attempts` et inscrit le **type** de l'erreur dans `last_error`, sans bloquer les autres ; un passage s'arrête au premier échec (repris au réveil suivant). Au-delà de 10 tentatives, l'événement reste en attente, visible ; la commande de rejeu et l'alerte viennent avec la supervision (E2.7, E13).
- **Réveil** : le worker qui sert la file `outbox` écoute `LISTEN outbox` (`OutboxListener`, reconnexion automatique) et diffère `core.dispatch_outbox` à chaque notification et à son démarrage ; la tâche est aussi périodique (`* * * * * */2`). Un verrou de file d'attente (`queueing_lock`) garde au plus un passage en attente, un verrou (`lock`) au plus un en cours.
- **Jobs terminés** : les workers suppriment les jobs réussis (`delete_jobs="successful"`) ; les jobs en échec restent dans `procrastinate.procrastinate_jobs` pour la supervision.

Handlers idempotents (`core.handlers`, E2.4) :

- **Déclaration** : `@event_handler(blueprint, Evenement, name="<module>.<nom>", queue=…)` dans le `handlers.py` du module ; le décorateur appelle `subscribe` et déclare la tâche Procrastinate (reprise bornée à 5 tentatives, attente exponentielle). Le corps reçoit `(uow, received)` : le `UnitOfWork` du job et un `ReceivedEvent` (`event_id`, `organization_id`, acteur, `occurred_at`, `correlation_id`, `event` reconstruit par `DomainEvent.from_payload`).
- **Exécution** (`run_handler`) : `UnitOfWork` dans l'organisation de l'événement (`organization_id` du job) ou en portée plateforme s'il n'en a pas ; insertion de `(event_id, handler_name)` dans `processed_event` (`ON CONFLICT DO NOTHING`) en premier : ligne déjà présente → fin sans effet ; deux jobs simultanés du même événement se sérialisent sur la clé primaire. Puis relecture de l'événement dans l'outbox et contrôle de cohérence avec les arguments (organisation, type, version : sinon `HandlerJobError`, sans marque), appel du corps. Marque et effet sont validés ensemble, ou aucun des deux.
- **Worker tué** : la transaction en cours est annulée par PostgreSQL ; le job reste `doing`. `core.retry_stalled_jobs` (chaque minute, file `default`) remet en `todo` les jobs des workers sans battement de cœur depuis 30 s ; rejoué, le job trouve sa marque si l'effet avait été validé.

### 9.3 Concurrence

| Situation | Mécanisme |
|---|---|
| Archivages concurrents dans un même document | `SELECT … FOR UPDATE` sur le document ; numéro attribué depuis `document.next_page_number` |
| Écritures concurrentes dans le journal | `pg_advisory_xact_lock(hashtext('audit:' || chain_id))` |
| Édition simultanée d'un brouillon | Verrou optimiste `ETag` / `If-Match` → `412` au second |
| Rejeu d'une action (connexion faible, synchronisation) | `Idempotency-Key` |
| Deux workers sur le même événement | `FOR UPDATE SKIP LOCKED` + `processed_event` |
| Jeton d'archivage obsolète | `draft_hash` recalculé et comparé → `ARCHIVE_TOKEN_STALE` |

---

## 10. Tâches asynchrones

### 10.1 Files et workers

| File | Worker | Contenu | Concurrence indicative (pilote) |
|---|---|---|---|
| `outbox` | `worker-default` | Dispatcher d'événements | 1 |
| `default` | `worker-default` | Handlers légers, notifications, tâches planifiées générales | 4 |
| `fixity` | `worker-default` | Vérifications d'intégrité, surveillance de réplication, balayage des orphelins | 1 |
| `ingest` 🔷 ARCH-05 | `worker-ingest` | Antivirus, conversion, OCR, transcription, dérivés | 2 (CPU) |
| `publication` | `worker-publisher` | Contrôles, génération et indexation publiques, retrait, expiration | 2 |

🔷 **ARCH-05** — Le dossier technique ne nommait pas la file du `worker-ingest` ; elle s'appelle `ingest`.

### 10.2 Règles communes à toute tâche

1. **Idempotente** : une clé d'idempotence métier est définie pour chaque tâche (ex. `page_id + engine + engine_version` pour l'OCR) ; rejouer la tâche ne crée ni doublon ni effet supplémentaire.
2. **Rejouable** : aucune hypothèse sur l'ordre d'exécution sans vérification de l'état en base.
3. **Contextualisée** : porte `organization_id` et un acteur ; ouvre son propre `UnitOfWork`.
4. **Bornée** : délai maximal et tentatives configurés par tâche ; reprise avec attente exponentielle ; erreur définitive → état d'échec visible (ex. import en état `failed`) + journal.
5. **Sans contenu dans les journaux** techniques : uniquement des identifiants.
6. **Les traitements lourds ne s'exécutent jamais dans l'API**, sauf l'aperçu WeasyPrint d'une page saisie (< 2 s, pool de processus de l'API).

### 10.3 Catalogue des tâches de la phase 1

| Tâche | File | Déclencheur | Effet |
|---|---|---|---|
| `core.dispatch_outbox` | outbox | NOTIFY + toutes les 2 s | Distribue les événements |
| `core.purge_idempotency_keys` | default | Quotidienne, 01:15 | Supprime les clés `Idempotency-Key` de plus de 7 jours (E2.5) |
| `core.purge_outbox` | default | Quotidienne, 01:30 | Supprime les événements distribués depuis plus de 90 jours (DB-21) |
| `core.purge_processed_events` | default | Quotidienne, 01:45 | Supprime les marques `processed_event` de plus de 90 jours |
| `core.retry_stalled_jobs` | default | Chaque minute | Remet en `todo` les jobs laissés `doing` par un worker sans battement de cœur depuis 30 s (E2.4) |
| `ingestion.verify_upload` | ingest | `UploadCompleted` | Taille, SHA-256, type réel (magic bytes), limites ZIP ; réécriture chiffrée (DEK d'organisation) sous clé adressée par contenu, `file_object`, `upload.scan_state` → `scanning` ou refus (E3.3c) |
| `ingestion.cleanup_uploads` | ingest | Horaire, :20 | Annule les téléversements multipart abandonnés après 24 h (E3.3c, H-24) |
| `ingestion.scan_upload` | ingest | `UploadVerified` | Antivirus ClamAV (`INSTREAM`, texte clair déchiffré en flux) → `file_object.scan_state` et `upload.scan_state` : `clean` ou `infected` (objet supprimé) ; clamd en panne = échec rejoué, jamais un succès (E3.4, INV-11) |
| `ingestion.convert_import` | ingest | `ImportUploaded` | Garde contre les macros, conversion, découpe en pages, miniatures → `ImportConverted` ou `ImportConversionFailed` (le PDF/A est fait à l'archivage, ADR 0029) |
| `ingestion.recognize_page` | ingest | `PageArchived` | OCR / transcription / texte natif → `page_text` → `PageTextUpdated` |

Réalisation (E6.1a) : `ingestion.recognize_page` ne traite que le **texte natif des blocs `text`** (moteur `native-text`, version `1`, qualité 1) : lecture du contenu scellé par `documents.read_sealed_content`, une ligne `page_text` courante par bloc, `PAGE_TEXT_RECORDED` (identifiants et moteur, jamais le texte) et `PageTextUpdated` dans la même transaction, acteur système `system:recognition`. Texte de PDF (E6.1b, ADR 0040) : la couche texte des blocs `pdf` est lue dans `archive` (clé de la page par `storage.PageKeys`, objet comparé à son empreinte, `pypdf` dans un processus séparé), moteur `pdf-text-layer`, `quality_score` inconnu, texte plafonné à 500 000 caractères (`truncated` au journal) ; un PDF scanné, chiffré ou abîmé ne donne aucun texte. OCR (E6.1c, ADR 0041) : les blocs `image` et les blocs `pdf` sans couche texte sont lus par Tesseract (`OcrEngine`, moteur `tesseract:fra`, version `<version de Tesseract>/1`) ; les PDF scannés sont rendus en images par `pypdfium2` (50 pages au plus, `truncated` au journal au-delà), les images ont au plus 50 millions de pixels, décodage et rendu dans un processus séparé à durée bornée ; `quality_score` est la moyenne des confiances du moteur ; les positions des mots vont dans un fichier `word_positions` (JSON, bucket `derivatives`, chiffré avec la clé de l'organisation) lié par `page_text.layout_file_id`. Transcription (E6.1d, ADR 0042) : les blocs `audio` sont décodés par ffmpeg (16 kHz mono, une heure au plus, `truncated` au journal au-delà) puis transcrits par faster-whisper dans un processus séparé (`TranscriptionEngine`, moteur `faster-whisper-<modèle>`, version `<version de faster-whisper>/1`) ; `quality_score` est la probabilité moyenne des mots ; les horodatages des mots (secondes) vont dans un fichier `word_positions`, comme pour l'OCR. Le handler s'abonne à `PageArchived` **par son nom** (`core.events.event_class`), car `archiving` et `ingestion` sont deux couches sœurs ; le worker importe d'abord les `events` de tous les modules (`worker.module_blueprints`). Relancer un moteur, ou en changer la version, ajoute une ligne et déplace `is_current` sans toucher à la page.
| `ingestion.make_derivatives` | ingest | `PageArchived` | Miniatures et versions légères des images, miniature de la première page des PDF → `block_derivative` (E6.3a, ADR 0043) ; copie légère Opus 48 kbps des enregistrements, jamais plus lourde que l'original (E6.3b, ADR 0044) |
| `ingestion.rerun_ocr` | ingest | `PageRecognitionRequested` (commande `kimoko ingestion rerun`, E6.4, ADR 0045) | Nouvelle version de `page_text` pour un moteur ou une version nouveaux, page scellée intacte |
| `publication.run_checks` | publication | `PublicationAuthorized`, recontrôle | Campagne de contrôles |
| `publication.generate_public_copy` | publication (`worker-publisher`) | `PublicationReady` (demande passée à `ready`, E11.3b, ADR 0072) | Copie publique + écriture bucket `public`, `pub`, lignes privées, journal `PUBLICATION_PUBLISHED` → `PublicationPublished` (E11.3b3) |
| `publication.on_page_archived` | publication (`default`) | `PageArchived` | Pages futures (H-03) : campagne limitée à la page (E11.7a, ADR 0079) |
| `publication.on_publication_published` | publication (`default`) | `PublicationPublished` | Rattrapage des pages futures écartées de la publication car archivées pendant sa campagne (E11.7a, ADR 0079) |
| `archiving.on_export_requested` | fixity | `ExportRequested` | Construit le paquet BagIt, le chiffre en flux dans `working`, le vérifie avec `verify_export.py` → `ready` ou `failed` (E13.4b, ADR 0093) |
| `archiving.on_page_withdrawn` | default | `PageWithdrawn` | Révoque les exports `ready` du document et supprime leur paquet de `working` (E13.4b2, ADR 0093) |
| `archiving.expire_exports` | fixity | Quotidienne, 01:20 | Exports `ready` échus → `expired`, paquet supprimé ; demandes sans suite → `failed` (`EXPORT_TIMED_OUT`) ; supprime les paquets d'exports terminés qu'un stockage en panne avait laissés (E13.4b2, ADR 0093) |
| `archiving.on_seal_verification_requested` | fixity | `SealVerificationRequested` | Recalcule les empreintes d'une page et les compare à son manifeste → `fixity_check` |
| `admin.on_fixity_failed` | default | `FixityFailed` | Alerte (E13.2a, ADR 0092) : notification `fixity_failed` à chaque `org_admin` et `archivist` de l'organisation (copie par e-mail par défaut), ligne `error` `fixity_alert` dans le journal technique ; identifiants et nom de la copie seulement |
| `publication.add_future_page` | publication (`worker-publisher`) | `PublicationPageReady` (page future dont la campagne est `passed`, E11.7a) | Ajout de la page à la publication en ligne : bucket `public`, `pub`, lignes privées, historique `PAGE_ADDED`, journal `PUBLICATION_PAGE_ADDED` (E11.7b, ADR 0080) |
| `publication.on_page_recheck_requested` | publication (`default`) | `PublicationPageRecheckRequested` (nouveau contrôle d'une page future bloquée) | Remplit la campagne de la page ; tout `passed` → `PublicationPageReady`, sinon `CHECK_FAILED` et notification (E11.7c, ADR 0081) |
| `publication.on_document_sealed` | publication | `DocumentSealed` | Non codé (E11.7a, ADR 0079) : après le scellement, plus aucune page ne s'archive (INV-10), donc plus de page future |
| `publication.on_page_withdrawn` | publication | `PageWithdrawn` | Remplace la page publique par la mention de retrait |
| `publication.on_consent_revoked` | publication (`worker-publisher`) | `ConsentRevoked` | Retire la page de chaque publication `published` ou `suspended` qui la contient : `pub` et bucket `public` (si `published`), `publication_page.withdrawn_at`, `public_representation.deleted_at`, historique `PAGE_REMOVED`, journal `PUBLICATION_PAGE_REMOVED` ; publication retirée par le système si plus aucune page (E12.3, ADR 0087) |
| `publication.unpublish` | publication | `PublicationWithdrawn`, `PublicationExpired`, `PublicationSuspended` | Désactive / supprime la copie publique, purge le cache, OAI-PMH `deleted`. Réalisation (E12.1a, ADR 0083) : un nom de tâche par évènement (`publication.unpublish`, `publication.unpublish_expired`, `publication.unpublish_suspended`), même corps ; suit l'état privé du moment, supprime `pub`, les objets du bucket `public` de la publication, marque `deleted_at` les fichiers privés ; rejouable |
| `publication.unpublish_suspended` | publication | `PublicationSuspended` | Même purge que `publication.unpublish`, sans marquer `deleted_at` des fichiers privés (état non terminal) ; un nom de tâche par évènement (E12.1b, ADR 0084) |
| `publication.republish` | publication | `PublicationResumed` | Refait la copie enregistrée à l'identique (logique de `publisher rebuild`, ADR 0073), sans relancer les contrôles ; si elle ne peut plus l'être, la tâche échoue visiblement (ADR 0084) |
| `publication.on_publication_resumed` | default | `PublicationResumed` | Rattrape les pages archivées pendant la suspension (campagnes H-03) et réémet `PublicationPageReady` pour les pages prêtes non publiées (ADR 0084) |
| `publication.update_public_options` | publication | `PublicationUpdated` | Relit les options privées et met à jour la seule ligne `pub.publication` active (`expires_at`, `download_terms`, `updated_at`), vide le cache, sans refaire de fichier ni toucher à la date OAI-PMH ; sans effet si la publication n'est pas `published` (E12.1c2, ADR 0085) |
| `publication.on_publication_updated` | default | `PublicationUpdated` | Si `future_pages_on` (`include_future_pages` passé à vrai), rattrape les pages futures (campagnes H-03) (E12.1c2, ADR 0085) |
| `publication.expire_due` | publication | Quotidienne | Traite les `expires_at` dépassés : une transaction par publication, acteur `system:publication-expiry` (E12.1a, ADR 0083) |
| `publication.collect_incoming_reports` | publication | Toutes les 5 minutes | Relève `pub.incoming_report` par lots de 200 : crée `publication_report` (contact scellé), historique `REPORTED`, journal `PUBLICATION_REPORTED`, notification `publication_reported` des `org_admin`, puis supprime la ligne publique ; rejouable, worker `publisher` seul (E12.2a, ADR 0086) |
| `storage.on_page_withdrawn` | default | `PageWithdrawn` avec effacement cryptographique | Destruction de la clé de page (E12.4c, ADR 0091), puis `PageCryptoShredded` |
| `ingestion.on_page_crypto_shredded` | default | `PageCryptoShredded` | Supprime le texte reconnu et les dérivés de la page (décision A, ADR 0091) |
| `storage.fixity_sweep` | fixity | Quotidienne, 03:00 (E13.2a, ADR 0092 ; la vérification ciblée d'un objet, `kimoko storage verify-file`, existe dès E3.6) | Par organisation et par copie configurée (principale ; réplique si `KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA`), les `ceil(N/30)` pages archivées vérifiées le moins récemment sur cette copie : chaque fichier de la page déchiffré et haché à nouveau, une transaction par page sous le verrou `seal.lock_verification`, pages retirées sautées ; base comparée au manifeste sur la principale seulement ; `fixity_check`, journal, `FixityFailed`. Code dans `admin/tasks.py` (liste des organisations) et `archiving.ArchiveFixitySweep` ; vérification ciblée : `kimoko storage fixity-sweep` ; `FIXITY_SWEEP_ENABLED` (vrai par défaut) |
| `storage.orphan_sweep` | fixity | Quotidienne | Purge les objets `archive` jamais référencés depuis 24 h |
| `storage.working_purge` | fixity | Quotidienne | Supprime les fichiers de `working` que plus rien n'utilise (ADR 0038) ; désactivée par défaut |
| `storage.replication_monitor` | fixity | Horaire | Retard de réplication, âge de la dernière sauvegarde |
| `audit.verify_chain` | default | Quotidienne (plateforme) | Recalcule chaque chaîne, alerte en cas de rupture |
| `identity.cleanup_invitations` | default | Quotidienne, 01:00 | Supprime les invitations en attente dont l'échéance est passée, organisation par organisation (E2.4b) ; les acceptées restent |
| `identity.cleanup_notifications` | default | Quotidienne, 01:05 | Supprime les notifications lues depuis plus de 180 jours, organisation par organisation (E2.6a) |

Les tâches des phases 2+ (`knowledge.segment_page`, `knowledge.embed_passages`, `knowledge.extract_entities`, `knowledge.propose_relations`, ancrage RFC 3161…) **ne sont pas déclarées** en phase 1.

---

## 11. Événements de domaine

Un événement est un fait passé, nommé au passé en anglais, immuable, versionné (`version`), qui ne contient **que des identifiants et des métadonnées** (jamais de contenu documentaire). La définition métier de chaque événement est dans `DOMAIN_MODEL.md` ; le tableau ci-dessous fixe qui l'émet et qui l'écoute.

| Événement | Émis par | Écouté par | Phase |
|---|---|---|---|
| `UploadCompleted` | `ingestion` | `ingestion` | 1 |
| `UploadVerified` | `ingestion` | `ingestion` | 1 |
| `ImportUploaded` | `archiving` | `ingestion` | 1 |
| `ImportConverted` | `ingestion` | `archiving` (passage en `awaiting_review`) | 1 |
| `ImportConversionFailed` | `ingestion` | `archiving` (passage en `failed`) | 1 |
| `PageArchived` | `archiving` | `ingestion`, `documents`, `publication` ; `knowledge`, `watch` (ph. 2–3) | 1 |
| `PageTextUpdated` | `ingestion` | `search` | 1 |
| `PageRecognitionRequested` | commande `kimoko ingestion rerun` | `ingestion` | 1 |
| `DocumentSealed` | `archiving` | `publication` | 1 |
| `PageWithdrawn` | `archiving` (seconde approbation, E12.4b, ADR 0089) | `publication`, `storage`, `archiving` (révocation des exports, E13.4b2) ; `search` sans abonnement : la recherche privée ne lit que les pages `archived` | 1 |
| `ConsentRevoked` | `provenance` | `publication` | 1 |
| `PublicationRequestSubmitted`, `PublicationRequestCancelled` | `publication` (E10.2a) | aucun abonné en phase 1 | 1 |
| `PublicationAuthorized` | `publication` (`POST …/authorize`, E10.3b) | `publication` (`publication.on_authorized` : remplit la campagne de contrôles et fait sortir la demande de `checking`) | 1 |
| `PublicationRecheckRequested` | `publication` (`POST …/recheck`, E10.3b) | `publication` (`publication.on_recheck_requested`, même effet) | 1 |
| `PublicationReady` | `publication` (fin de campagne `complete_campaign`, levée d'un doute `POST …/override`, E11.3b1) | publisher (`publication.generate_public_copy`, file `publication`, `worker-publisher`, E11.3b3) | 1 |
| `PublicationPageReady` | `publication` (`publication.on_page_archived`, `publication.on_publication_published`, E11.7a) | publisher (E11.7b) ; aucun abonné avant | 1 |
| `PublicationPublished` | `publication` (publisher, E11.3b3) | `watch` (ph. 3) | 1 |
| `PublicationWithdrawn`, `PublicationExpired`, `PublicationSuspended`, `PublicationResumed`, `PublicationUpdated` | `publication` | `publication` (publisher) | 1 |
| `FixityFailed` | `storage` | `admin` (alerte) | 1 |
| `AuditVerificationRequested` | `admin` (`POST /audit:verify`, `/platform/audit:verify`) | `admin` (`admin.on_audit_verification_requested` : vérifie la chaîne et termine le rapport, E2.2b) | 1 |
| `ExportRequested` | `archiving` (`POST /documents/{id}/exports`) | `archiving` (`archiving.on_export_requested`, E13.4b) | 1 |
| `SealVerificationRequested` | `archiving` (`POST /pages/{id}/seal:verify`) | `archiving` (`archiving.on_seal_verification_requested`, E5.8) | 1 |
| `ActiveAccountInvited` | `identity` (`POST /organizations/{id}/invitations`, compte déjà actif) | `identity` (`identity.on_active_account_invited` : e-mail « une invitation vous attend », E2.6c) | 1 |
| `NotificationCreated` | `core.notifications` (`Notifier.notify`, pour le module producteur) | `identity` (`identity.on_notification_created` : copie par e-mail si le type et l'organisation la demandent, H-31, E2.6b) | 1 |

🔷 **ARCH-06** — Les événements `UploadCompleted`, `ImportUploaded`, `ImportConverted`, `PageTextUpdated`, `PublicationReady`, `PublicationPublished`, `PublicationExpired`, `PublicationSuspended`, `PublicationResumed` et `FixityFailed` complètent la liste du dossier technique (qui nommait `PageArchived`, `PublicationAuthorized`, `PublicationWithdrawn`, `DocumentSealed`, `PageWithdrawn`, `ConsentRevoked`). Ils formalisent des enchaînements qui y étaient décrits.

Un module qui émet un événement le déclare dans `core.events` (classe : dataclass figée dérivant de `DomainEvent`, avec `event_type`, `version`, `aggregate_type`, `aggregate_field`, enregistrée à la déclaration ; E2.3a) dans l'epic qui l'émet pour la première fois, et dans son `README.md` ; un module qui l'écoute l'enregistre dans son `handlers.py` (`subscribe`, `blueprint` : §9.2). Un événement n'est jamais utilisé pour une requête synchrone (pas de « demande-réponse » par événement).

---

## 12. Flux principaux

Les règles métier détaillées de chaque flux (préconditions, contrôles, codes d'erreur) sont dans `DOMAIN_MODEL.md` et `API_SPECIFICATION.md`. Ici : qui fait quoi, dans quel ordre, dans quelle transaction.

### 12.1 Téléverser un fichier (bloc ou import)

```mermaid
sequenceDiagram
  participant W as App web
  participant API as api
  participant S3 as MinIO working
  participant WI as worker-ingest

  W->>API: POST /uploads (taille, type annoncé, sha256 annoncé)
  API-->>W: URL présignées multipart (reprise par part)
  W->>S3: envoi des parts (reprises si coupure)
  W->>API: POST /uploads/{id}/complete
  API->>API: file_object scan_state=pending ; outbox UploadCompleted
  WI->>S3: lecture ; empreinte calculée = annoncée ? ; type réel (magic bytes) ; ClamAV
  WI->>API: (base) scan_state = clean | infected | rejected
```

Un fichier n'est utilisable dans un bloc ou un import que s'il est `clean` et appartient à l'organisation.

### 12.2 Archiver une page (P3)

```mermaid
sequenceDiagram
  actor A as Auteur
  participant W as App web
  participant API as api (archiving)
  participant DB as kimoko_private
  participant S3 as MinIO
  participant KMS as OpenBao

  A->>W: « Archiver la page »
  W->>API: POST /pages/{id}/archive:preview
  API->>API: contrôles préalables (R5)
  API->>API: rendu PDF/A d'aperçu (pool de processus) + veraPDF
  API->>API: draft_hash = SHA-256(JSON canonique du brouillon)
  API-->>W: aperçu + résultats des contrôles + archive_token (15 min, lié à draft_hash)
  A->>W: confirme « Cette page deviendra définitive »
  W->>API: POST /pages/{id}/archive {archive_token} + Idempotency-Key
  API->>DB: BEGIN ; SET LOCAL ; SELECT document FOR UPDATE ; non scellé ?
  API->>API: vérifie jeton (signature, expiration, draft_hash identique)
  API->>KMS: génère DEK de page (enveloppée par la KEK de l'organisation)
  API->>S3: copie chiffrée des fichiers + PDF/A vers archive (Object Lock)
  API->>API: manifeste + sealed_hash
  API->>DB: numéro définitif ; state=archived ; page_seal ; page_key
  API->>DB: audit_log PAGE_ARCHIVED ; outbox PageArchived ; réponse idempotente
  API->>DB: COMMIT
  API-->>W: page archivée (cadenas, empreinte courte, date)
  Note over API,S3: Après COMMIT, par événements : OCR / transcription,<br/>dérivés, indexation, pages futures (H-03)
```

Points d'architecture : l'empreinte de scellement porte sur le **manifeste** (H-20) ; l'OCR est un dérivé recalculable hors scellement ; l'archivage groupé (H-07) = une transaction par page, dans l'ordre affiché.

### 12.3 Importer un fichier (P4)

```mermaid
stateDiagram-v2
  [*] --> uploaded
  uploaded --> scanning : UploadCompleted
  scanning --> failed : infecté / type interdit
  scanning --> converting : ImportUploaded
  converting --> awaiting_review : ImportConverted (PDF/A + aperçus par page)
  converting --> failed : erreur de conversion
  awaiting_review --> accepted : revue page par page + acceptation
  awaiting_review --> rejected : abandon
  accepted --> [*]
```

À l'acceptation (`archiving`, une transaction par page, dans l'ordre) : création de chaque page et archivage par la **même méthode interne** que le flux 12.2, la revue page par page tenant lieu d'aperçu. L'original est conservé dans `archive` avec son empreinte et relié à l'import.

### 12.4 Sceller un document (P6)

`POST /documents/{id}/seal` avec la confirmation forte → `DocumentSealService` (une transaction) : verrou du document, vérification de l'absence de brouillons, droit, `sealed_at`, journal `DOCUMENT_SEALED`, outbox `DocumentSealed` (aucun handler de publication : plus aucune page ne s'archive, donc plus de page future, ADR 0079). Le trigger de base refuse ensuite toute insertion de page (INV-10).

### 12.5 Corriger une erreur (P7)

`ErratumService` crée une page **brouillon** en fin de document portant `corrects_page_id`. Elle suit ensuite le flux normal d'archivage. Le renvoi affiché sur la page corrigée est **calculé à la lecture** ; la page corrigée n'est jamais modifiée.

### 12.6 Publier (P5 → P8)

```mermaid
sequenceDiagram
  actor A as Auteur
  participant API as api (publication)
  participant DB as kimoko_private
  participant WP as worker-publisher
  participant DBP as kimoko_public
  participant S3U as bucket public
  participant RP as proxy (cache)

  A->>API: POST /publication-requests (périmètre : document, pages ou blocs)
  A->>API: POST /publication-requests/{id}/authorize (déclaration)
  API->>DB: state=authorized ; journal ; outbox PublicationAuthorized
  WP->>DB: publication_check_run ; exécute chaque règle active
  alt une règle bloquante ≠ passed (failed, uncertain, error, skipped)
    WP->>DB: needs_correction (ou rejected) ; notification ; journal
  else toutes les règles bloquantes = passed
    WP->>WP: génère la copie publique (blocs autorisés, métadonnées nettoyées,<br/>texte public filtré, is_unsourced calculé)
    WP->>S3U: dépose la copie (adressage par empreinte)
    WP->>DBP: upsert pub.publication, pub.page, pub.block, pub.search_entry (une transaction)
    WP->>DB: state=published ; publication_history ; journal ; outbox PublicationPublished
    WP->>RP: purge par clé de publication
  end
```

Propriétés :

- La copie publique est **générée une seule fois** par page (la page archivée ne change plus) ; régénération seulement si une règle de nettoyage change de version (commande dédiée). Réalisation (E11.2c1, ADR 0069) : les fichiers sont produits par `PublicCopyMaker` dans un processus `spawn` borné, puis chacun repasse les règles `security.formats` et `hidden_metadata.strip` et son empreinte avant de pouvoir sortir.
- L'écriture dans `kimoko_public` est **idempotente** (`upsert` par identifiant) ; un échec entre l'écriture publique et la mise à jour privée est rattrapé par rejeu.
- Ordre d'écriture : objets du bucket `public` d'abord, lignes `pub` ensuite, état privé `published` en dernier. Ainsi, aucune ligne publique ne référence un objet absent, et l'état privé ne dit jamais « publié » avant que ce soit vrai.

Réalisation (E11.3b1, ADR 0072) : les deux passages d'une demande à `ready` (fin de campagne par `complete_campaign`, levée d'un doute qui rend la campagne passante) écrivent `PublicationReady` (`request_id`, `document_id`, `run_id`) dans l'outbox, dans la même transaction. Le handler du publisher vit dans `publication/publisher/handlers.py`, que seul le publisher et les points d'entrée peuvent importer (`publisher-only`) : `worker.EXTRA_HANDLERS` le charge en plus des `handlers.py` des modules. `worker-publisher` passe sa `PublicZone` aux tâches par `JobResources.public_zone` (typé `object` : `core` ne nomme pas le publisher), et `PublicZone.settings` lui donne le stockage privé et le service de clés pour lire et déchiffrer les fichiers archivés. Le service de publication (E11.3b3) s'exécute dans la transaction privée du handler, la demande verrouillée ; un rejeu reprend les identifiants de la publication privée, ou à défaut ceux de `pub` (publication active de même organisation et même slug, pages par numéro).

Reconstruction (E11.3c, ADR 0073) : `kimoko publisher rebuild --org <slug>` (dans `worker-publisher`) refait la zone publique d'une organisation depuis la zone privée seule. Le verrou consultatif `kimoko.publisher:{organization_id}` est pris en mode partagé par chaque publication et en mode exclusif, pour toute sa durée, par la reconstruction : aucune publication ne tourne pendant ce temps. Une publication dont les clés ou empreintes refaites diffèrent des valeurs enregistrées n'est pas touchée (`mismatch`, code de sortie 1).

### 12.7 Pages futures (H-03)

`PageArchived` → `publication.on_page_archived` : pour chaque publication active du document avec `include_future_pages = true` (et si le paramètre d'organisation `publication.auto_publish_future_pages` est actif), campagne de contrôles limitée à la page ; tout `passed` → génération et publication de la page ; sinon la page reste non publiée, la demande passe en `needs_correction` pour cette page, l'auteur est notifié, les pages déjà publiées ne sont pas affectées.

Réalisation (E11.7a, ADR 0079) : H-03 vit dans `publication/services/future_pages.py` (`check_future_pages`), pas dans un module `workflows`. Les handlers `publication.on_page_archived` et `publication.on_publication_published` tournent sur la file `default` et n'écrivent jamais la zone publique (INV-3). La demande **reste `published`** (aucune transition vers `needs_correction`) : une page bloquée donne une entrée `publication_history` `CHECK_FAILED` et la notification `publication_needs_correction` à `requested_by`. Une page qui passe tout émet `PublicationPageReady`, que le publisher consomme depuis E11.7b. `publication.on_publication_published` rattrape les pages archivées pendant la campagne de la demande, que `publish_ready_request` écarte (`checked_pages`, INV-11). Une publication suspendue n'en reçoit pas (rattrapage à la reprise, E12.1). `publication.on_document_sealed` n'est pas codé : après le scellement, plus aucune page ne s'archive (INV-10).

Réalisation (E11.7b, ADR 0080) : `publication.add_future_page` (file `publication`, `worker-publisher`) ajoute la page à la publication en ligne, sous le verrou d'organisation partagé, après avoir revérifié l'état de la demande et de la publication, H-03, la campagne de la page (INV-11) et le périmètre (INV-3, INV-12). Ordre d'écriture de §12.6 : bucket `public`, `pub` (`add_page`, qui ne touche pas les autres pages), puis `publication_page`, `public_representation`, `PAGE_ADDED` et `PUBLICATION_PAGE_ADDED`, enfin la purge. Un rejeu reprend l'identifiant `pub` de la page de même numéro. Une reconstruction (`publisher rebuild`) refait le même état.

Réalisation (E11.7c, ADR 0081) : une page future bloquée se débloque par une décision humaine.

- **Levée d'un doute** sur un résultat de sa dernière campagne. Si la campagne devient prête, `PublicationPageReady` part.
- **Nouveau contrôle de la page** : l'API ouvre la campagne et émet `PublicationPageRecheckRequested`, et `publication.on_page_recheck_requested` (file `default`) la remplit hors de la requête HTTP.

La demande reste `published`.

### 12.8 Retirer, expirer, suspendre une publication

| Action | Déclencheur | Effet dans la zone publique |
|---|---|---|
| Retrait | `POST /publications/{id}/withdraw` | `is_active=false`, suppression de `pub.search_entry` et des objets `public` (H-23), purge du cache, OAI-PMH `deleted` |
| Expiration | `publication.expire_due` | Identique au retrait |
| Suspension (modération, H-12) | `POST /publications/{id}/suspend` (org_admin, platform_operator) | Zone publique purgée comme un retrait (`pub`, objets `public`, cache, OAI-PMH `deleted`) ; enregistrements privés conservés ; la reprise refait la copie à l'identique, sans recontrôle (ADR 0084) |
| Révocation d'un consentement | `ConsentRevoked` | Retrait des pages concernées |

L'historique et les empreintes restent dans `publication_history`. **La page archivée n'est jamais touchée.**

### 12.9 Retrait exceptionnel d'une page archivée (H-02)

Demande → deux approbations distinctes (`org_admin` + `archivist`) → `PageWithdrawalService` (une transaction) : `state='withdrawn'`, quarantaine, journal, outbox `PageWithdrawn` → `publication.on_page_withdrawn` remplace la page publique par la mention de retrait ; `search` retire la page de l'index ; si effacement cryptographique demandé, `storage.on_page_withdrawn` détruit la clé de page (journal `PAGE_CRYPTO_SHREDDED`). Le numéro reste réservé ; l'empreinte et le journal sont conservés ; aucun objet du bucket `archive` n'est supprimé. Réalisation (E12.4b1, ADR 0089) : la seconde approbation exécute dans sa transaction (`documents.api.mark_page_withdrawn`, `executed_at`, `PAGE_WITHDRAWN`, `PageWithdrawn`) ; la mention publique et la décision C arrivent en E12.4b2 (ADR 0090 : `publication.on_page_withdrawn` réutilise le corps d'E12.3, la ligne `pub.page` devient la mention au même numéro, `publisher rebuild` la refait depuis l'historique `PAGE_REMOVED` de cause `page_withdrawn`), l'accès des approbateurs à la quarantaine en E12.4b3 (port `documents.PageWithdrawals` rempli par `archiving.RecordedWithdrawals`, comme `PageSeals` ; lecture journalisée `PAGE_QUARANTINE_READ`), l'effacement cryptographique en E12.4c (ADR 0091 : `storage.on_page_withdrawn` efface la clé, `ingestion.on_page_crypto_shredded` supprime texte reconnu et dérivés, la quarantaine se ferme ; le texte des blocs `text` reste en clair dans `block`, limite à trancher).

### 12.10 Rechercher (P9, P10)

- **Privé** : `search` construit **une seule requête SQL** qui combine la condition de droits produite par `AccessPolicy.filter_query('document.read')`, la RLS, la requête plein texte, le classement, l'extrait et la pagination. Aucun résultat n'est filtré après classement ni compté hors droits.
- **Public** : `public-api` interroge `pub.search_entry` (même algorithme, autre base). Les compteurs exposés sont des estimations calculées sur le seul contenu public.

### 12.11 Synchronisation hors connexion (P11)

```mermaid
sequenceDiagram
  participant U as Auteur (hors ligne)
  participant PWA as PWA (service worker + Dexie)
  participant API as api

  U->>PWA: crée document, pages, blocs ; photos, audio
  PWA->>PWA: Dexie : brouillons + fichiers + file d'opérations (op_id UUIDv7)
  Note over PWA: retour du réseau
  PWA->>API: téléversements multipart repris par part (H-24 : version réduite d'abord si connexion faible, original ensuite)
  PWA->>API: POST /sync/drafts (lot d'opérations, Idempotency-Key = op_id)
  API-->>PWA: résultat par opération ; conflits signalés
  PWA->>U: indicateur de synchronisation ; conflit → version serveur gardée, version locale conservée en copie de brouillon
```

Aucune action irréversible (archiver, sceller, publier, retirer) n'est possible hors connexion : la PWA désactive ces actions et l'API refuse toute opération irréversible arrivant par `/sync`.

---

## 13. Stockage objet

### 13.1 Buckets

| Bucket | Contenu | Object Lock | Chiffrement | Écrivains | Lecteurs |
|---|---|---|---|---|---|
| `working` | Fichiers des brouillons, téléversements en cours, originaux importés non acceptés | non | enveloppe par organisation | api, workers | api, workers |
| `archive` | Fichiers scellés : fichiers de blocs, représentation archivable PDF/A, originaux importés acceptés, manifestes | **oui** (governance, rétention illimitée) | enveloppe **par page** | api, workers — **une seule écriture, à l'archivage** | api, workers |
| `derivatives` | Dérivés recalculables : OCR (hOCR/ALTO, JSON de positions), texte, miniatures, versions légères | non | enveloppe par organisation | workers | api, workers |
| `public` | Copies publiques et leurs dérivés | non | aucun (contenu public) ; intégrité par empreinte | **worker-publisher uniquement** | public-api, portail |

### 13.2 Adressage par contenu

Clé d'objet : `{org_id}/{document_id}/{page_id}/{role}/{sha256}.{ext}`. Une clé = une empreinte : un objet n'est jamais écrasé ; un même contenu n'est stocké qu'une fois par page et par rôle.

Bucket `public` (E11.3a, ADR 0071) : `{organization_id}/{publication_id}/{publication_page_id}/{kind}/{sha256}.{ext}`, avec les seuls identifiants de la zone publique, jamais ceux d'une page ou d'un bloc privé ; écriture conditionnelle (`IfNoneMatch: *`), un objet déjà présent étant le même contenu.

### 13.3 Chiffrement d'enveloppe (résumé)

KEK par organisation dans OpenBao ; DEK par page archivée (AES-256-GCM par segments), stockée enveloppée dans `page_key`. Empreintes toujours calculées sur le **clair**. Format du conteneur chiffré documenté dans `docs/storage-format.md` (nécessaire à l'export et à la restauration hors plateforme). Détails : `SECURITY_MODEL.md`.

### 13.4 Objets orphelins

Les écritures S3 de l'archivage précèdent le COMMIT. Si la transaction échoue, les objets écrits deviennent orphelins. `storage.orphan_sweep` supprime les objets du bucket `archive` **jamais référencés** par un `file_object` depuis plus de 24 h. C'est la **seule** suppression permise dans `archive`, exécutée par un compte de service dédié, jamais par l'API.

Garde-fous (E5.7a, ADR 0037) : la tâche est désactivée par défaut (`ORPHAN_SWEEP_ENABLED`) ; au-delà de 100 orphelins, un passage échoue sans rien supprimer ; seules les clés de la forme écrite par l'archivage, sous le préfixe d'une organisation connue, sont examinées ; la suppression vise une version précise et chaque purge est journalisée (`ORPHAN_PURGED`).

Dans `working`, `storage.working_purge` (E5.7b, ADR 0038) supprime les aperçus d'archivage après 24 h, et les fichiers de bloc ou preuves de consentement non référencés après 7 jours ; la ligne `file_object` reste, marquée `purged_at`.

### 13.5 Intégrité et copies

Trois copies ✅ : MinIO principal, réplique de site (MinIO), copie hors site chiffrée (restic). `storage.fixity_sweep` vérifie chaque copie ; un échec déclenche une alerte, une entrée de journal et la restauration depuis une copie saine (runbook).

---

## 14. Recherche

| Élément | Phase 1 | Phase 2 | Plus tard |
|---|---|---|---|
| Interface | `SearchBackend.search(query, filters, viewer)` | inchangée | inchangée |
| Implémentation privée | `PostgresFtsBackend` sur le texte des pages archivées (config `french` + `unaccent`) ; brouillons de l'utilisateur via `pg_trgm` | `HybridBackend` : FTS + pgvector sur `passage`, fusion RRF | `OpenSearchBackend` si les volumes l'exigent (ADR) |
| Recherche publique | `public-api` sur `pub.search_entry` | idem + passages publics | idem |
| Droits | Dans la requête SQL, avant classement et comptage | idem | idem (filtre au niveau de la requête du moteur) |
| Qualité | Jeu d'évaluation `tests/fixtures/search_eval/` (ADR 0056, `make eval-search`) | idem, comparaison FTS vs hybride | idem |

Les positions des mots (OCR, transcription, texte natif) sont conservées dans les dérivés et servent au surlignage dans la visionneuse.

---

## 15. Zone publique

### 15.1 Composition

| Élément | Emplacement | Règle |
|---|---|---|
| Schéma `pub` de `kimoko_public` | `backend/migrations/public/` | Ne contient que ce qui est publié ; dénormalisé pour la lecture |
| Publisher | `backend/src/kimoko/modules/publication/publisher/` | Seul code qui écrit dans `pub` et dans le bucket `public` ; au démarrage, `worker-publisher` vérifie qu'il est connecté en `publisher_writer` à `kimoko_public` et qu'il atteint le bucket, sinon il s'arrête ; purge du cache par `Surrogate-Key: pub-<publication_id>`, seulement journalisée tant qu'aucun cache n'est déployé (ADR 0071) |
| API publique | `backend/src/kimoko/public_api/` (`routers/` : publications, search, cite, reports, oai_pmh) | Lecture seule ; modèles propres ; n'importe aucun module privé. Ce que `public_api` ne peut pas importer (sessions en lecture seule, signature des curseurs, gestionnaires d'erreurs, limitation de débit) est construit par `main_public_api.py` et lu par les routeurs dans `app.state` (`public_api/dependencies.py`) ; la limitation de débit est en mémoire par instance (ADR 0074) |
| Portail | `frontend/apps/portal` | N'appelle que `/public/v1` ; n'importe jamais `packages/api-private` |

### 15.2 Propriété de sécurité recherchée

Même si l'API publique ou le portail contenaient un bogue, **ils ne pourraient pas exposer une page privée**, parce qu'ils n'ont physiquement accès qu'à des données déjà publiées. Toute évolution qui affaiblirait cette propriété (vue partagée, lien de base de données, réplication logique de tables privées, cache commun) est interdite sans ADR accepté par Gael.

### 15.3 Signalements (H-12)

Le bouton « Signaler » du portail appelle `POST /public/v1/reports`. 🔷 **ARCH-07** — `public-api` étant en lecture seule sur `pub`, le signalement est écrit dans une table dédiée du schéma public en **ajout seul** (`pub.incoming_report`, rôle `public_reader` avec `INSERT` uniquement sur cette table) ; `worker-publisher` la relève périodiquement et la transfère vers la file de traitement de l'organisation (`publication_report`, base privée). C'est l'unique écriture autorisée depuis la zone publique, sans aucune lecture de données privées. Réalisation (E12.2a, ADR 0086) : `GET /public/v1/reports/challenge` donne un jeton anti-robot signé ; `POST /public/v1/reports` écrit dans une transaction propre (les autres routes restent en `READ ONLY`) et répond toujours `202` une fois l'origine et le jeton acceptés ; la relève est la tâche `publication.collect_incoming_reports`. Droits : `DATABASE_DESIGN.md` §16 ; jeton et origine : `SECURITY_MODEL.md` §13.5.

---

## 16. Front-end

### 16.1 Organisation

```
frontend/
├── apps/
│   ├── web/          # PWA privée : Vite + React 18 + TanStack Router/Query + Workbox + Dexie
│   └── portal/       # Portail public : Next.js 15 App Router (SSR)
├── packages/
│   ├── ui/           # Tailwind + shadcn/ui ; composants de confiance
│   ├── api-private/  # client et types générés depuis contracts/openapi-private.json
│   ├── api-public/   # client et types générés depuis contracts/openapi-public.json
│   └── i18n/         # catalogues fr (défaut), en
└── e2e/              # Playwright
```

Dépendances autorisées : `web` → `ui`, `api-private`, `i18n` ; `portal` → `ui`, `api-public`, `i18n` ; `ui` → `i18n`. `ui` n'importe aucun client d'API.

### 16.2 PWA privée (`apps/web`)

| Couche | Emplacement | Rôle |
|---|---|---|
| Routes | `src/routes/` | TanStack Router, une route par écran (Mes documents, Atelier, Éditeur de page, Import, Publication, Recherche, Administration) |
| Fonctionnalités | `src/features/<domaine>/` | Composants, hooks TanStack Query, formulaires d'un domaine (`documents`, `archiving`, `imports`, `publication`, `search`, `admin`) |
| Hors connexion | `src/offline/` | Base Dexie (brouillons, fichiers, file d'opérations), moteur de synchronisation, détection de qualité de connexion (H-24) |
| Client API | `src/api/` | Instance du client généré, intercepteurs (jeton, `X-Organization-Id`, `Idempotency-Key`) |
| i18n | `src/i18n/` | Initialisation de `react-i18next` |

État : état serveur dans TanStack Query ; état hors connexion dans Dexie ; aucun autre store global. Authentification : OIDC Authorization Code + PKCE, jeton d'accès court en mémoire, rafraîchissement par rotation. Mise en œuvre (E1.6) : bibliothèque `oidc-client-ts` (`src/auth/`), retour de connexion sur `/auth/callback`, service d'identité déduit de l'adresse de la page (`app.<domaine>` → `auth.<domaine>/realms/kimoko`, même convention que le Caddyfile ; variable de construction `VITE_OIDC_AUTHORITY` pour s'en écarter), aucun jeton dans `localStorage` ni `sessionStorage` (seuls l'état et le vérificateur PKCE y passent le temps de la redirection) ; un rechargement de page repasse par Keycloak, sans ressaisie tant que la session Keycloak est ouverte, et revient à l'écran quitté (chemin interne porté par l'état de connexion). Organisation active : `default_organization_id` de `GET /me` (H-29), dernier choix mémorisé dans le navigateur par commodité, envoyée en `X-Organization-Id` par l'intercepteur de `src/api/`. Sur `403 MFA_REQUIRED`, l'application propose de se reconnecter avec `acr_values=mfa` (H-27).

Application installable (E14.1a) : le service worker `/sw.js` ne met en cache que l'application (scripts, styles, HTML, polices, icônes, manifeste), jamais une réponse de l'API ni un fichier de document (`SECURITY_MODEL.md` §16). Une nouvelle version n'est jamais appliquée par un rechargement automatique : elle est proposée au changement d'écran et rechargée à la demande, dans le seul onglet concerné.

Ouverture sans réseau (E14.1b) : l'application vérifie que le service de connexion répond avant de s'y rendre ; sinon elle reste affichée et l'explique. Ouverte sans réseau, elle ne montre aucun document, la session n'existant qu'en mémoire.

### 16.3 Portail (`apps/portal`)

Rendu serveur, cache HTTP court (`s-maxage=300`) avec clés de purge par publication, poids cible < 300 Ko par page hors image, accessibilité WCAG 2.1 AA / RGAA. Routes : accueil, résultats, organisation, publication, page (`p/[org]/[slug]/[number]`), mentions légales.

Mise en œuvre (E11.6a) : routes `/` (publications récentes et organisations, curseurs `cursor` et `organizations`) et `/o/[org]` (tri `sort=recent|title|date`), liens simples `<a>`, tri et pagination sans JavaScript. Le portail appelle `public-api` directement (`KIMOKO_PUBLIC_API_URL`) et lui transmet le seul en-tête `X-Forwarded-For` du visiteur. **Aucun cache pour l'instant**, en écart au `s-maxage=300` ci-dessus, tant qu'aucun cache avec purge n'est déployé ([ADR 0078](adr/0078-portail-sans-cache-et-adresse-du-visiteur.md)).

Mise en œuvre (E11.6b) : routes `/p/[org]/[slug]` (termes de la publication, pages `order=number|chronology`, 50 par liste, curseur) et `/p/[org]/[slug]/[number]` (blocs et marques de confiance, erratum, pages voisines, citation et exports, PDF et empreinte si le téléchargement est autorisé ; lien canonique = permalien). Un numéro non canonique (`012`, `0`, `12a`) répond `404` sans appel à l'API. Les mentions légales restent à faire.

Mise en œuvre (E11.6c1) : route `/recherche`, formulaire `GET` sans JavaScript (aussi sur l'accueil). Avec un mot, `/public/v1/search` (pages) ; avec des filtres seuls, `/public/v1/publications`. Les années deviennent `from=AAAA-01-01` et `to=AAAA-12-31` (début de la page dans le premier cas, chevauchement de la période du document dans le second). L'extrait est découpé en texte, jamais injecté en HTML ; les résultats sont en `noindex`. Le surlignage de la page ouverte vient avec E11.6c2.

### 16.4 Composants de confiance (uniques)

| Composant | Affiche | Règle |
|---|---|---|
| `<ContentBadges status origin validation>` | Statut, origine, niveau de validation | Couleur + icône + texte, jamais la couleur seule |
| `<Unsourced>` | « Non sourcé » | Obligatoire pour tout contenu sans source |
| `<Citation>` | Référence stable et bouton « Citer » ; avec la propriété `published` (portail) : identifiant public, « Copier la citation » (avec le permalien) et formats d'export. Seul le bouton de copie s'exécute dans le navigateur | Identifiant public H-18 |
| `<SealBadge>` | Cadenas, empreinte courte, date d'archivage | Pages archivées |

Ils vivent dans `packages/ui` et sont utilisés par les deux applications. Aucune autre implémentation n'est admise.

---

## 17. Points d'extension (interfaces remplaçables)

Chaque technologie susceptible de changer est cachée derrière une interface (Protocol Python) avec une implémentation par défaut et, si utile, une implémentation de test. Le choix de l'implémentation se fait **par configuration**, jamais par condition dans le code métier.

| Interface | Module | Implémentation phase 1 | Implémentation de test | Alternatives prévues |
|---|---|---|---|---|
| `ObjectStore` | `storage` | `S3ObjectStore` (MinIO) | MinIO Testcontainers | Tout stockage compatible S3 avec Object Lock |
| `KeyProvider` | `storage` | `OpenBaoKeyProvider` ; `LocalKeyProvider` (dev, pilote) | `LocalKeyProvider` | HSM |
| `OcrEngine` | `ingestion` | Tesseract 5 (français), appelé directement, hOCR (ADR 0041) | moteur factice déterministe | PaddleOCR |
| `TranscriptionEngine` | `ingestion` | faster-whisper, ffmpeg (ADR 0042) | moteur factice déterministe | autres modèles Whisper |
| `DocumentConverter` | `ingestion` | LibreOffice headless | fichiers pré-convertis | — |
| `PdfaRenderer` / `PdfaValidator` | `archiving` | WeasyPrint / veraPDF | réels (rapides) | — |
| `VirusScanner` | `ingestion` (`publication` lit seulement `scan_state`, ADR 0071) | ClamAV (`clamd`) | faux scanner (EICAR reconnu) | — |
| `PiiDetector` | `publication` | Presidio + spaCy + reconnaisseurs locaux | détecteur à règles | — |
| `PublicationCheck` | `publication/checks/` | Registre déclaratif de règles | règles factices | Nouvelles règles par ajout de classe + ligne de `publication_policy` |
| `SearchBackend` | `search` | `PostgresFtsBackend` | réel (Testcontainers) | `HybridBackend` (ph. 2), `OpenSearchBackend` |
| `Notifier` | `identity` / `core` | SMTP | boîte de réception en mémoire | — |
| `TimestampAuthority` | `core` | horloge serveur + journal chaîné | horloge figée | RFC 3161 (ph. 2, H-17) |
| `AiProvider` | `ai` (ph. 2) | — | faux fournisseur qui enregistre les requêtes | Ollama, vLLM, fournisseur distant autorisé |
| `ExternalSourceConnector` | `watch` (ph. 3) | — | — | OAI-PMH, HAL, OpenAlex (licence déclarée obligatoire, H-04) |

---

## 18. Préparation des phases 2 à 4

Ce qui est fait **dès la phase 1** pour ne pas avoir à refondre :

- Les paquets `knowledge`, `ai`, `immersion`, `laboratory`, `transmission`, `watch` existent vides (un `README.md`) et figurent dans les contrats d'import ; leurs noms et leur place dans les couches sont figés.
- Les noms de tables, d'énumérations et d'endpoints des phases 2+ sont **réservés** (`DATABASE_DESIGN.md`, `API_SPECIFICATION.md`) ; aucun code ne les utilise à un autre usage.
- `PageArchived` est l'unique point d'entrée des traitements de connaissance (segmentation, entités, embeddings) : ils se brancheront comme nouveaux abonnés, sans modifier `archiving`.
- `SearchBackend` permet d'ajouter la recherche par le sens sans toucher aux appelants.
- `AuthorizedPassage` (ph. 2) ne pourra être construit que par la fonction d'accès de `knowledge` ; toute donnée envoyée à l'IA passera par `AiGateway`. Ces deux types sont la frontière INV-4 pour l'IA.
- Les colonnes `status`, `origin`, `validation_level` et la table `validation_transition_rule` existent dès la phase 1 (H-01).
- La colonne `audience` (H-09) permet d'ajouter des niveaux intermédiaires de visibilité sans migration de structure.

Ce qui n'est **pas** fait en phase 1 : extension `pgvector` activée, modèles d'IA embarqués, GPU, bus d'événements externe, OpenSearch, Kubernetes.

Évolution envisagée après le pilote (phase 4, E42) : instances PostgreSQL séparées privée/publique, réplicas en lecture, partitionnement par organisation, MinIO distribué, workers OCR sur GPU, CDN pour le portail, éventuellement Kafka (en remplaçant le dispatcher de l'outbox) et Kubernetes. Aucune de ces évolutions ne change le découpage en modules ni la séparation des zones.

---

## 19. Observabilité et gestion des erreurs

### 19.1 Trois journaux distincts

| Journal | Contenu | Stockage | Règle |
|---|---|---|---|
| **Journal métier** (`audit_log`) | Opérations métier, acteur, objet, métadonnées | `kimoko_private`, chaîné | Ajout seul ; jamais de contenu documentaire |
| **Journaux techniques** | Événements applicatifs structurés (JSON), erreurs, durée des requêtes et tâches | Loki, 30 jours | Jamais de contenu documentaire ni de donnée personnelle ; filtre dans `core.observability` |
| **Traces et métriques** | OpenTelemetry → Prometheus / Grafana | Prometheus | Étiquettes sans donnée personnelle |

Chaque requête et chaque tâche portent un identifiant de corrélation propagé de l'API aux tâches (via la charge utile des événements).

### 19.2 Métriques minimales

Longueur et âge des files Procrastinate, événements outbox en attente et en échec, erreurs par endpoint, latence p95, taux de contrôles `failed` / `uncertain`, échecs d'intégrité, retard de réplication, âge de la dernière sauvegarde réussie, résultat de la dernière vérification de la chaîne d'audit, pages archivées et utilisateurs actifs (critères du pilote). Tableaux et alertes : `DEPLOYMENT.md`.

### 19.3 Erreurs

- Erreurs métier : exceptions typées de `core.errors` → `problem+json` avec `code` stable (liste dans `API_SPECIFICATION.md`).
- Erreurs techniques inattendues : `500` générique sans détail interne, journalisée avec l'identifiant de corrélation.
- Tâches : erreur transitoire → nouvelle tentative avec attente ; erreur définitive → état d'échec métier visible + journal + métrique.
- Un contrôle de publication en erreur produit `error`, qui **n'est jamais** un succès (INV-11).

---

## 20. Fonctions de contrôle de l'architecture

L'architecture est protégée par des vérifications automatiques, exécutées en CI. Les modifier pour les faire passer est interdit (`CLAUDE.md` §14).

| Vérification | Où | Protège |
|---|---|---|
| Contrats `import-linter` et `check_module_boundaries.py` | `make lint` | §5 (couches, façades, pureté du domaine, confinement ORM, publisher seul écrivain) |
| Test de configuration des conteneurs | `tests/security/test_compose_isolation.py` | §3.3 (aucune variable privée dans `public-api`, identifiants publics en écriture seulement dans `worker-publisher`) |
| Tests d'invariants | `tests/invariants/` | INV-1 à INV-12, par l'API et par SQL direct |
| Tests canaris | `tests/security/` | Aucune fuite vers la zone publique, une autre organisation, un compteur |
| Snapshot OpenAPI | `tests/contract/` | Contrats d'API versionnés |
| Migrations up/down | CI | Réversibilité, triggers, RLS, droits présents |
| Règle ESLint `no-restricted-imports` | `make lint` | Portail isolé du client privé |
| Test d'idempotence des handlers | `tests/integration/core/` | Un événement rejoué n'a qu'un effet métier |

---

## 21. Décisions d'architecture (ADR)

| ADR | Objet | Quand |
|---|---|---|
| 0001 | Hypothèses initiales H-01 à H-24 | E0.5 |
| 0002 | Stack technique (Python/FastAPI, React, PostgreSQL, Procrastinate, MinIO, Keycloak, OpenBao) — H-14 validée ✅ le 30/11/2026 | E0.5 |
| 0003 | Séparation physique privée / publique, publisher seule passerelle | E0.5 |
| 0004 | Monolithe modulaire, façades `api.py`, contrats d'import ; précisions ARCH-01, ARCH-02 | E0 |
| 0005 | Outbox transactionnelle + Procrastinate, handlers idempotents (ARCH-04), files (ARCH-05), catalogue d'événements (ARCH-06) | E2 |
| 0006 | Adressage par contenu, chiffrement d'enveloppe par page, effacement cryptographique, balayage des orphelins | E3 |
| 0007 | Signalements publics en ajout seul (ARCH-07) | E12 |
| 0008 | Observabilité et filtrage des journaux (ARCH-03) | E0 ou E13 |
| 0009 | Nom du produit : Kimoko ; niveaux de nom (marque, interface, technique) ; contrôle `check_forbidden_names` | E0 |

Les ADR 0004 à 0008 sont **proposés** par ce document ; ils sont rédigés au moment de l'epic indiqué et restent au statut « proposé » jusqu'à validation.

---

## 22. Correspondance epics → composants

| Epic | Composants principaux touchés |
|---|---|
| E0 Fondations | Arborescence, `core` (config, db, ids, clock, errors, pagination, i18n, observabilité), Compose, CI, contrats d'import |
| E1 Identité, isolation | `identity`, `core.tenancy`, `core.security`, RLS, Keycloak |
| E2 Journal et outbox | `core.audit`, `core.events`, dispatcher, `processed_event` |
| E3 Stockage | `storage`, buckets, OpenBao, `ingestion.scan_upload` |
| E4 Documents et brouillons | `documents`, `provenance` (sources, sensibilité) |
| E5 Archivage d'une page | `archiving`, `storage` (DEK, Object Lock), `PdfaRenderer`, `PdfaValidator` |
| E6 Texte reconnu et dérivés | `ingestion` (OCR, transcription, dérivés) |
| E7 Import | `archiving.ImportService`, `ingestion.convert_import` |
| E8 Scellement, erratum, chronologie | `archiving` |
| E9 Recherche privée | `search` |
| E10 Publication : demandes et contrôles | `publication` (workflows, `checks/`) |
| E11 Base publique, publisher, API publique, portail | `publication/publisher`, `public_api`, `apps/portal` |
| E12 Retrait, expiration, suspension, signalements, retrait de page | `publication`, `archiving.PageWithdrawalService`, `storage` |
| E13 Administration, intégrité, sauvegardes | `admin`, `storage.fixity_sweep`, `audit.verify_chain`, sauvegardes |
| E14 PWA hors connexion | `apps/web/src/offline`, endpoint `/sync/drafts` |
| E15 Durcissement | Charge, sécurité, accessibilité, tableaux de bord |

Le détail des tâches et des critères d'acceptation est dans `ROADMAP.md`.
