# DEPLOYMENT.md — Déploiement et exploitation de Kimoko

> **Pack Claude Code**, fichier 7/8 · **Version** 1.0 — 30/11/2026 · **Emplacement** : `docs/DEPLOYMENT.md`
> **Dérivé de** : `docs/dossier-technique.md` (§4.5, §4.6, §5.4, §13) ; aligné sur `ARCHITECTURE.md` (§3), `DATABASE_DESIGN.md` (§3, §20) et `SECURITY_MODEL.md` (§9, §18, §19).
> **Lire avant de** : toucher à `infra/`, aux `Dockerfile`, au `Makefile`, à la CI (`.github/workflows/`), à la configuration (variables, secrets), aux sauvegardes, à la supervision ou aux procédures d'exploitation.

Ce document décrit **comment la plateforme est construite, configurée, déployée, sauvegardée, supervisée et mise à jour**. Il ne contient pas de fichiers de configuration complets : ceux-ci sont écrits dans `infra/` pendant l'implémentation (epics E0, E13, E15) en respectant les règles ci-dessous.

**Marqueurs** : ✅ décision de Gael · 🟡 H-xx hypothèse du dossier technique · 🔷 ARCH / DB / SEC-xx précisions des fichiers précédents · 🔷 **DEP-xx** précision apportée par ce document (à reporter dans un ADR au moment de l'epic concerné).

---

## Sommaire

1. [Principes de déploiement](#1-principes-de-déploiement)
2. [Environnements](#2-environnements)
3. [Topologie du pilote](#3-topologie-du-pilote)
4. [Images](#4-images)
5. [Services (Docker Compose)](#5-services-docker-compose)
6. [Réseaux](#6-réseaux)
7. [Volumes et données persistantes](#7-volumes-et-données-persistantes)
8. [Configuration et secrets](#8-configuration-et-secrets)
9. [Initialisation d'une instance](#9-initialisation-dune-instance)
10. [Proxy (Caddy)](#10-proxy-caddy)
11. [Stockage objet (MinIO)](#11-stockage-objet-minio)
12. [Base de données (PostgreSQL)](#12-base-de-données-postgresql)
13. [Identité (Keycloak) et clés (OpenBao)](#13-identité-keycloak-et-clés-openbao)
14. [Intégration et livraison continues](#14-intégration-et-livraison-continues)
15. [Mise en production et retour arrière](#15-mise-en-production-et-retour-arrière)
16. [Sauvegardes et restauration](#16-sauvegardes-et-restauration)
17. [Supervision et alertes](#17-supervision-et-alertes)
18. [Journaux techniques](#18-journaux-techniques)
19. [Tâches planifiées](#19-tâches-planifiées)
20. [Exploitation courante et runbooks](#20-exploitation-courante-et-runbooks)
21. [Environnement de développement](#21-environnement-de-développement)
22. [Montée en charge après le pilote](#22-montée-en-charge-après-le-pilote)
23. [Précisions DEP-xx](#23-précisions-dep-xx)

---

## 1. Principes de déploiement

| Principe | Application |
|---|---|
| Souveraineté ✅ | Hébergement **sur site ou chez un hébergeur du pays** ; aucune dépendance à un service en nuage étranger pour le fonctionnement (H-15) |
| Open source ✅ | Tous les composants d'exécution sont open source |
| Simplicité ✅ | **Docker Compose** pour le pilote ; **pas de Kubernetes ni de Kafka** en phase 1 |
| Une instance, plusieurs organisations | Une installation sert toutes les organisations ; l'isolation est logique (RLS, clés, préfixes) |
| Application à douze facteurs | Configuration par variables d'environnement, secrets par fichiers montés (`*_FILE`), processus sans état, journaux sur la sortie standard |
| Images immuables | Une image construite une fois, promue de `staging` à `prod` sans reconstruction ; étiquetée par version sémantique et empreinte |
| Moindre privilège | Un jeu d'identifiants par service (base, stockage, clés) ; réseaux séparés (`ARCHITECTURE.md` §3.3) |
| Reproductibilité | Dépendances verrouillées, images de base épinglées par empreinte, infrastructure décrite dans le dépôt (`infra/`) |
| Réversibilité | Migrations réversibles, retour à l'image précédente possible |
| Trois copies ✅ | Site principal, site secondaire (réplique), copie hors site chiffrée |

---

## 2. Environnements

| Environnement | Où | Données | Objectif | Particularités |
|---|---|---|---|---|
| `dev` | Poste du développeur, `infra/compose/docker-compose.yml` | Factices (`kimoko seed-dev`) | Développement | OpenBao en mode dev ou `LocalKeyProvider` ; MinIO mono-nœud avec Object Lock ; certificats locaux ; Keycloak avec realm importé et comptes de test |
| `test` | CI (GitHub Actions), conteneurs éphémères (Testcontainers) | Fixtures | Tests automatisés | PostgreSQL 16, MinIO ; ClamAV optionnel (marqueur `slow`) ; aucun accès réseau externe |
| `staging` | Serveur dédié chez l'hébergeur | Démonstration, ou copie **anonymisée** validée | Recette, tests de restauration mensuels, ZAP hebdomadaire | Même configuration que `prod` (`docker-compose.prod.yml`), dimensionnement réduit |
| `prod` | Serveur principal + site secondaire + stockage hors site | Réelles | Pilote | MFA obligatoire pour les rôles sensibles, OpenBao scellé avec Shamir 2 sur 3, TLS interne, organisation canari (SEC-19) |

Règles :
- Aucune donnée réelle hors de `prod` sans anonymisation validée par écrit (SEC §18).
- Un environnement est identifié par `KIMOKO_ENVIRONMENT` ; certaines commandes refusent de s'exécuter selon sa valeur (`seed-dev` interdit hors `dev`, destruction de volumes interdite en `prod`).

---

## 3. Topologie du pilote

### 3.1 Schéma

```mermaid
flowchart LR
  subgraph Internet
    U[Utilisateurs<br/>PWA, portail]
    H[Moissonneurs]
  end
  subgraph SP["Serveur principal — hébergeur du pays"]
    C[proxy<br/>Caddy]
    A[api ×2]
    PA[public-api ×2]
    PO[portal]
    WE[web<br/>statique]
    WD[worker-default]
    WI[worker-ingest]
    WP[worker-publisher]
    PG[(PostgreSQL 16<br/>kimoko_private<br/>kimoko_public)]
    M1[(MinIO)]
    KC[Keycloak]
    OB[OpenBao]
    CL[ClamAV]
    OBS[Prometheus, Grafana,<br/>Loki, Alertmanager]
  end
  subgraph SS["Site secondaire"]
    M2[(MinIO réplique)]
    PGR[(Dépôt pgBackRest)]
  end
  subgraph HS["Hors site"]
    R[(Dépôt restic chiffré)]
  end
  U --> C
  H --> C
  M1 -- réplication de site --> M2
  PG -- WAL continu + sauvegardes --> PGR
  M1 -- restic hebdomadaire --> R
  PGR -- copie --> R
```

### 3.2 Dimensionnement indicatif

| Élément | Pilote (≈ 10 000 pages, 50 utilisateurs) | Cible de charge (×3) |
|---|---|---|
| Serveur principal | 8 vCPU, 32 Go de RAM, 2 To SSD (stockage objet extensible) | 16 vCPU, 64 Go |
| Site secondaire | 4 vCPU, 8 Go, capacité de stockage ≥ principal | idem |
| Hors site | Stockage objet ou disque chiffré, capacité ≥ 1,5 × données archivées | idem |
| OCR / transcription | CPU (Whisper `small`/`medium` en int8) | GPU optionnel en phase 2 |

Estimation du volume archivé : 10 000 pages × ~25 Mo en moyenne (originaux haute définition + PDF/A) ≈ 250 Go, plus les dérivés (~15 %) 🔷 DEP-01. À réviser avec le fonds réel du pilote.

### 3.3 Noms de domaine

| Nom | Service |
|---|---|
| `portail.<domaine>` | Portail public (Next.js) + `/public/v1` + `/oai` |
| `app.<domaine>` | PWA privée + `/api/v1` |
| `auth.<domaine>` | Keycloak (pages de connexion uniquement ; console d'administration non exposée) |
| `files.<domaine>` | Points d'accès MinIO pour les URL présignées (privées et publiques) 🔷 DEP-02 |

---

## 4. Images

| Image | Construite depuis | Contenu | Utilisée par |
|---|---|---|---|
| `kimoko-backend:<version>` | `backend/Dockerfile` | Python 3.12, code `kimoko`, dépendances verrouillées (`uv`), WeasyPrint et ses polices libres, veraPDF, `python-magic` | `api`, `worker-default`, `worker-publisher`, `public-api`, `migrate` |
| `kimoko-backend-ingest:<version>` | `backend/Dockerfile.ingest` | Image backend + LibreOffice headless (profil sans macros, ADR 0048), Tesseract (`fra`, `eng` + langues locales disponibles), ffmpeg, faster-whisper et ses modèles **embarqués** (révision épinglée). Ni OCRmyPDF, ni Ghostscript, ni qpdf, ni exiftool, ni mat2 (ADR 0048) | `worker-ingest` |
| `kimoko-web:<version>` | `frontend/apps/web` | PWA construite, servie par Nginx statique (sans module dynamique) | `web` |
| `kimoko-portal:<version>` | `frontend/apps/portal` | Next.js en mode `standalone` | `portal` |

Règles de construction :
- Images de base **épinglées par empreinte** (`python:3.12-slim@sha256:…`, `node:22-slim@sha256:…`), reconstruites au moins mensuellement.
- Constructions **multi-étapes** : aucun outil de compilation dans l'image finale.
- `backend/Dockerfile.ingest` est **autonome** : il reprend la construction de `backend/Dockerfile` depuis les mêmes images de base épinglées, au lieu de `FROM kimoko-backend:<version>` (étiquette locale mutable) ; les deux fichiers sont à garder alignés (ADR 0012).
- Utilisateur **non root** (UID fixe 10001) ; `HEALTHCHECK` défini ; `ENTRYPOINT ["kimoko"]` pour les images backend.
- Aucun secret, aucune donnée, aucun fichier `.env` dans une image ; `.dockerignore` strict.
- Les modèles (Tesseract, Whisper, spaCy) sont téléchargés **à la construction** depuis des sources vérifiées (empreinte), jamais à l'exécution.
- Étiquettes : version sémantique (`1.4.2`), empreinte Git courte (`1.4.2-a1b2c3d`) ; `latest` interdit en `staging`/`prod`.
- Analyse Trivy à chaque construction ; vulnérabilité critique ou élevée corrigeable → échec.
- SBOM (CycloneDX) produit et archivé avec chaque version 🔷 DEP-03.

---

## 5. Services (Docker Compose)

Fichiers : `infra/compose/docker-compose.yml` (base et développement), `infra/compose/docker-compose.prod.yml` (surcharge `staging`/`prod`).

Le projet Compose s'appelle `kimoko` (`name: kimoko`). Chaque service applicatif porte un `container_name` explicite : `kimoko-api`, `kimoko-worker-default`, `kimoko-worker-ingest`, `kimoko-worker-publisher`, `kimoko-public-api`, `kimoko-portal`, `kimoko-web`, `kimoko-database` (service `postgres`), `kimoko-storage` (service `minio`). Les autres services gardent leur nom standard. Il n'y a **pas** de conteneur `kimoko-search` en phase 1 : la recherche est dans PostgreSQL ; ce nom est réservé à un éventuel moteur dédié (E36, par ADR).

| Service | Image | Commande | Réseaux | Réplicas (prod) | Limites indicatives | Santé | Dépend de |
|---|---|---|---|---|---|---|---|
| `proxy` | caddy (épinglée) | — | edge | 1 | 1 CPU, 512 Mo | `/healthz` Caddy | api, public-api, portal, web, keycloak |
| `api` | kimoko-backend | `api` | edge, private | 2 | 2 CPU, 2 Go | `GET /api/v1/ready` | postgres, minio, keycloak, openbao, migrate (terminé) |
| `worker-default` | kimoko-backend | `worker --queue default,outbox,fixity` | private | 1 | 1 CPU, 1 Go | `kimoko worker-healthcheck` (battement, DEP-04) | postgres, minio, openbao |
| `worker-ingest` | kimoko-backend-ingest | `worker --queue ingest` | private-internal (sans sortie) | 1 | 4 CPU, 8 Go | sonde du worker | postgres, minio, clamav, openbao |
| `worker-publisher` | kimoko-backend | `worker --queue publication` | private, public | 1 | 2 CPU, 2 Go | sonde du worker | postgres, minio, openbao (pas d'antivirus, ADR 0071) |
| `public-api` | kimoko-backend | `public-api` | edge, public | 2 | 1 CPU, 1 Go | `GET /public/v1/ready` | postgres (base publique), minio (bucket public) |
| `portal` | kimoko-portal | — | edge | 1 | 1 CPU, 1 Go | `GET /api/health` (Next.js) | public-api |
| `web` | kimoko-web | — | edge | 1 | 0,25 CPU, 128 Mo | `GET /` | — |
| `postgres` | postgres:16 (+ extensions) | — | private, public | 1 | 4 CPU, 12 Go | `pg_isready` | — |
| `minio` | minio (épinglée) | `server` | private, public | 1 (pilote) | 2 CPU, 4 Go | `/minio/health/live` | — |
| `keycloak` | keycloak (épinglée) | `start --optimized` | edge, private | 1 | 2 CPU, 2 Go | `/health/ready` | postgres (base `keycloak` dédiée) |
| `openbao` | openbao (épinglée) | `server` | private | 1 | 0,5 CPU, 512 Mo | `/v1/sys/health` | — |
| `clamav` | clamav (épinglée) | `clamd` | private-internal | 1 | 1 CPU, 3 Go | `clamdscan --ping` | — |
| `smtp-relay` (**dev seulement**, ADR 0019) | mailpit (épinglée) | — | edge, private | — | 0,5 CPU, 128 Mo | `mailpit readyz` | — |
| `migrate` | kimoko-backend | `migrate` (`alembic upgrade head` sur les deux bases) | private, public | exécution unique | — | code de sortie | postgres |
| `prometheus`, `alertmanager`, `grafana`, `loki`, `promtail` | images épinglées | — | monitoring | 1 | selon charge | natifs | — |
| `pgbackrest` | image dédiée | planifié | private, backup | — | — | — | postgres |
| `restic` | image dédiée | planifié | backup | — | — | — | minio |

Règles communes à tous les services :
- `read_only: true` quand c'est possible (backend, web, portal) avec un `tmpfs` pour `/tmp` ; `cap_drop: [ALL]` ; `security_opt: [no-new-privileges:true]`.
- `restart: unless-stopped` ; arrêt propre (`stop_grace_period` 30 s pour les workers, qui terminent leur tâche courante).
- Aucune exposition de port sur l'hôte **sauf** le proxy (80/443) ; les consoles MinIO, Keycloak (administration), OpenBao, Grafana sont accessibles uniquement par le VPN ou le bastion d'administration.
- Journaux sur la sortie standard au format JSON.
- ClamAV met à jour ses signatures via un **miroir** interne ou un conteneur `freshclam` dédié ayant seul accès sortant 🔷 DEP-05.

---

## 6. Réseaux

| Réseau | Membres | Sortie Internet | Rôle |
|---|---|---|---|
| `ingress` | proxy seul | oui (ports 80/443 publiés ; ACME) | Seul réseau non interne avec `egress` (ADR 0010) |
| `egress` | freshclam seul | oui | Mise à jour des signatures ClamAV 🔷 DEP-05 |
| `edge` | proxy, api, public-api, portal, web, keycloak, minio (URL présignées, `files.<domaine>`), smtp-relay (dev seulement, ADR 0019) | via proxy uniquement (`internal: true`, ADR 0010) | Entrée des requêtes |
| `private` | api, worker-default, worker-publisher, postgres, minio, keycloak, openbao, pgbackrest | non (sauf envoi SMTP depuis `api` / `worker-default` / `keycloak` vers le relais de messagerie ; en dev, le relais est la boîte locale `smtp-relay`, ADR 0019) 🔷 DEP-06 | Zone privée |
| `private-internal` | worker-ingest, clamav, et accès à postgres, minio, openbao via des alias dédiés | **aucune** (`internal: true`) | Traitements de fichiers isolés |
| `public` | public-api, worker-publisher, postgres, minio | non | Zone publique |
| `monitoring` | prometheus, grafana, loki, promtail, alertmanager + cibles `/metrics` | non (sauf envoi des alertes) | Supervision |
| `backup` | pgbackrest, restic | vers le site secondaire et hors site uniquement | Sauvegardes |

En pilote, PostgreSQL et MinIO appartiennent à la fois à `private` et `public` (instance unique) : l'isolation repose sur les rôles et clés distincts (`ARCHITECTURE.md` §3.4). `public-api` **n'a pas** de route vers `openbao` ni vers les buckets privés.

Pare-feu de l'hôte : entrée 443 (et 80 pour la redirection et les défis ACME) ; SSH ou VPN d'administration restreint par adresses ; tout le reste fermé.

---

## 7. Volumes et données persistantes

| Volume | Contenu | Sauvegarde |
|---|---|---|
| `pgdata` | Données PostgreSQL (`kimoko_private`, `kimoko_public`, `keycloak`) | pgBackRest (§16) |
| `minio-data` | Objets de tous les buckets | Réplication de site + restic |
| `openbao-data` | Stockage chiffré d'OpenBao | Instantané chiffré quotidien + clés de descellement hors ligne |
| `keycloak-data` | Aucun état durable hors base (thèmes et realm dans l'image ou `infra/`) | — |
| `caddy-data` | Certificats et état ACME | Reconstructible |
| `prometheus-data`, `loki-data`, `grafana-data` | Métriques (30 j), journaux (30 j), tableaux de bord | Tableaux de bord versionnés dans `infra/observability/` |
| `clamav-db` | Signatures | Reconstructible |

Les volumes de production sont sur des disques chiffrés de l'hôte. Les commandes `docker compose down -v` et toute suppression de volume sont **interdites** en `staging`/`prod` (cibles `make` protégées par `KIMOKO_ENVIRONMENT`).

---

## 8. Configuration et secrets

### 8.1 Principes

- Configuration lue par `core.config` (Pydantic Settings), une classe par processus : `ApiSettings`, `WorkerSettings`, `PublisherSettings`, `PublicApiSettings`, `MigrateSettings` (processus `migrate`, seul à lire `MIGRATION_DATABASE_*`, ADR 0011). Dans `WorkerSettings`, les variables propres à une file (SMTP, `MAIL_FROM`, `KIMOKO_APP_URL` et `orphan_sweep` pour `worker-default`, ClamAV pour `worker-ingest`) sont facultatives et exigées au démarrage par la file qui en a besoin. Une variable inattendue pour un processus n'est **pas** lue ; une variable obligatoire absente empêche le démarrage.
- Tout secret est fourni par **fichier monté** (`<NOM>_FILE`), jamais par variable en clair en `staging`/`prod` 🔷 DEP-07.
- `infra/compose/.env.example` documente **toutes** les variables avec des valeurs factices ; il est vérifié en CI contre les classes de configuration (aucune variable manquante ou orpheline).
- Les paramètres métier par organisation sont en base (`organization.settings`), pas dans l'environnement.

### 8.2 Variables principales

| Variable | Processus | Description |
|---|---|---|
| `KIMOKO_ENVIRONMENT` | tous | `dev`, `test`, `staging`, `prod` |
| `KIMOKO_PUBLIC_URL`, `KIMOKO_APP_URL` | api, public-api, worker-publisher ; `KIMOKO_APP_URL` aussi pour worker-default (liens des e-mails de notification, E2.6b) | URL publiques (citations, liens permanents) |
| `KIMOKO_API_URL` | web, api | URL publique de l'API privée, utilisée par la PWA |
| `KIMOKO_PUBLIC_API_URL` | **portal uniquement** | Adresse interne de `public-api` pour le rendu serveur ; fixée dans `docker-compose.yml` (`http://public-api:8000`), absente de `.env.example` (E11.6a) |
| `KIMOKO_STORAGE_BUCKET_WORKING`, `…_ARCHIVE`, `…_DERIVATIVES`, `…_PUBLIC` | api, workers, public-api (selon le bucket) | Noms des quatre buckets ; une variable par bucket, car leurs règles diffèrent (Object Lock, zone publique) |
| `PRIVATE_DATABASE_URL` + `PRIVATE_DATABASE_PASSWORD_FILE` | api, workers | Connexion `app_rw` à `kimoko_private` |
| `PUBLIC_DATABASE_WRITER_URL` + `…_PASSWORD_FILE` | **worker-publisher uniquement** | Connexion `publisher_writer` à `kimoko_public` |
| `PUBLIC_DATABASE_READER_URL` + `…_PASSWORD_FILE` | **public-api uniquement** | Connexion `public_reader` |
| `MIGRATION_DATABASE_URL` + `…_PASSWORD_FILE` | **migrate uniquement** | Connexion `app_owner` |
| `S3_ENDPOINT`, `S3_PRESIGN_ENDPOINT` | api, workers, public-api | Points d'accès interne et public (URL présignées) |
| `S3_PRIVATE_ACCESS_KEY_FILE`, `S3_PRIVATE_SECRET_KEY_FILE` | api, workers | Clés des buckets `working`, `archive`, `derivatives` |
| `S3_PUBLIC_WRITER_ACCESS_KEY_FILE`, `…_SECRET_KEY_FILE` | **worker-publisher uniquement** | Écriture du bucket `public` |
| `PUBLIC_CACHE_PURGE_URL` | **worker-publisher uniquement** (facultative) | Point de purge interne du cache public (DEP-09) ; vide tant qu'aucun cache n'est déployé, la purge est alors seulement journalisée (ADR 0071) |
| `S3_PUBLIC_READER_ACCESS_KEY_FILE`, `…_SECRET_KEY_FILE` | **public-api uniquement** | Lecture du bucket `public` |
| `S3_ORPHAN_SWEEPER_ACCESS_KEY_FILE`, `…_SECRET_KEY_FILE` | **worker-default** (tâche `storage.orphan_sweep` seulement) | Seul compte autorisé à contourner la rétention, pour les objets jamais référencés |
| `ORPHAN_SWEEP_ENABLED` | **worker-default** | Active `storage.orphan_sweep` ; `false` par défaut, à remettre à `false` avant toute restauration de la base (§16.4, ADR 0037) |
| `WORKING_PURGE_ENABLED` | **worker-default** | Active `storage.working_purge` (fichiers inutilisés de `working`) ; `false` par défaut (ADR 0038) |
| `FIXITY_SWEEP_ENABLED` | **worker-default** | Active `storage.fixity_sweep` ; `true` par défaut (ADR 0092) |
| `KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA`, `S3_REPLICA_ENDPOINT` | **worker-default** (facultatives) | Bucket et point d'accès de la réplique de l'archive, vérifiée par `storage.fixity_sweep` ; réplique ignorée si le bucket est vide, point d'accès `S3_ENDPOINT` si vide (ADR 0092) |
| `S3_FIXITY_READER_ACCESS_KEY_FILE`, `…_SECRET_KEY_FILE` | **worker-default** (exigées si une réplique est nommée) | Compte `svc-fixity-reader`, lecture seule de la réplique ; `svc-private` n'y a aucun accès (ADR 0092) |
| `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` (adresse interne), `OIDC_JWKS_CACHE_SECONDS`, `OIDC_MFA_ACR_VALUES` (JSON, H-26) | api | Validation des jetons, second facteur (SEC-01) |
| `KEYCLOAK_ADMIN_URL` (adresse interne), `KEYCLOAK_ADMIN_REALM`, `KEYCLOAK_ADMIN_CLIENT_ID`, `KEYCLOAK_ADMIN_CLIENT_SECRET_FILE` | api | Création de comptes, e-mail d'activation, groupe `mfa-required` (droits limités, E1.5c) |
| `KEY_PROVIDER` (`openbao` \| `local`), `OPENBAO_ADDR`, `OPENBAO_TOKEN_FILE` / `LOCAL_MASTER_KEY_FILE` | api, workers | Fournisseur de clés (SEC-05) |
| `ACTION_TOKEN_HMAC_KEY_FILE` | api | Signature des jetons d'archivage et des liens de téléchargement d'export |
| `CURSOR_HMAC_KEY_FILE` | api, public-api | Signature des curseurs de pagination (clés distinctes par service) |
| `REPORT_CHALLENGE_KEY_FILE` | public-api | Signature des jetons anti-robot du signalement public (ADR 0086) ; clé propre à `public-api`, jamais montée dans la zone privée |
| `CLAMAV_HOST`, `CLAMAV_PORT` | worker-ingest | Antivirus ; pas dans worker-publisher, dont la copie publique ne rejoue pas l'antivirus (ADR 0071) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD_FILE`, `MAIL_FROM` | api, worker-default | Notifications par e-mail |
| `UPLOAD_LIMITS` (JSON) | api | Tailles maximales par usage (SEC §12.2) |
| `RATE_LIMITS` (JSON) | api, public-api | Limites applicatives (API §10.4). Sur `public-api`, compteur en mémoire de chaque réplica : la limite effective est multipliée par le nombre de réplicas (ADR 0074) |
| `KIMOKO_OAI_REPOSITORY_NAME`, `KIMOKO_OAI_ADMIN_EMAIL` | **public-api uniquement** | `Identify` d'OAI-PMH : nom du dépôt (`Kimoko` par défaut) et adresse de contact, obligatoire (ADR 0077) |
| `FORWARDED_ALLOW_IPS` | **public-api uniquement** | Réglage de `public-api`, transmis à uvicorn par `kimoko public-api` (E11.5) ; vaut `*` : uvicorn prend l'adresse du client dans `X-Forwarded-For` posé par le proxy, que comptent les limites par adresse. Sûr seulement tant que `public-api` n'a aucun port publié et n'est joignable que par le proxy (ADR 0074) |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `LOG_LEVEL` | tous | Observabilité |
| `WORKER_CONCURRENCY` | workers | Concurrence par file |
| `PREVIEW_POOL_SIZE`, `PREVIEW_TIMEOUT_SECONDS` | api | Pool de rendu d'aperçu |

Règle vérifiée par `tests/security/test_compose_isolation.py` : les variables marquées « uniquement » n'apparaissent **que** dans la définition du service indiqué, et `public-api` ne reçoit **aucune** variable `PRIVATE_*`, `S3_PRIVATE_*`, `OPENBAO_*`, `KEY_*`.

### 8.3 Gestion des secrets

| Secret | Génération | Rotation |
|---|---|---|
| Mots de passe PostgreSQL (`app_owner`, `app_rw`, `publisher_writer`, `public_reader`, `keycloak`) | Aléatoire 32 octets à l'initialisation | Annuelle ou après incident |
| Clés MinIO par service | Aléatoire à l'initialisation | Annuelle |
| Jeton OpenBao de l'application | Politique limitée (`datakey`, `decrypt` sur `transit/keys/org-*`), durée renouvelable | Renouvellement automatique ; rotation trimestrielle |
| Clés HMAC (jetons d'action, curseurs, jetons anti-robot du signalement) | Aléatoire 32 octets | Annuelle, avec période de chevauchement (clé précédente acceptée en vérification) |
| Secret du client d'administration Keycloak | Keycloak | Annuelle |
| Clés de descellement OpenBao | Cérémonie d'initialisation, Shamir 2 sur 3 | Re-clé en cas de départ d'un porteur |
| Clés des sauvegardes (pgBackRest, restic) | Aléatoires, conservées **hors** de l'hôte (coffre physique ou gestionnaire de secrets de l'organisation principale) | Selon politique ; jamais perdues |

Stockage sur l'hôte : répertoire `/etc/kimoko/secrets/` (propriétaire root, `0400`), monté en lecture seule par service via les `secrets` de Compose 🔷 DEP-08. Procédure de rotation : `docs/runbooks/rotation-secrets.md`.

---

## 9. Initialisation d'une instance

Ordre à respecter (script `infra/bootstrap.sh` ou procédure manuelle documentée, idempotente) :

| Étape | Action | Vérification |
|---|---|---|
| 1 | Préparer l'hôte : disques chiffrés, pare-feu, Docker, horloge NTP synchronisée | `timedatectl` synchronisé (H-17) |
| 2 | Générer les secrets (§8.3) dans `/etc/kimoko/secrets/` | Droits `0400` |
| 3 | Démarrer `postgres` ; exécuter `infra/postgres/init/00-init.sh`, qui applique `init/sql/01-roles.sql` et `init/sql/02-databases.sql` (rôles, bases, `REVOKE` par défaut, `pg_hba.conf`) ; les extensions viennent de la migration E0 (ADR 0010) | `test_database_separation` en mode diagnostic |
| 4 | Démarrer `minio` ; exécuter `infra/minio/init.sh` : buckets, Object Lock sur `archive`, versionnement, politiques par service, utilisateurs de service | Écriture d'un objet de test verrouillé, tentative de suppression refusée |
| 5 | Démarrer `openbao` ; cérémonie d'initialisation (Shamir 2/3), descellement, moteur `transit`, politique applicative, jeton applicatif | `bao status` descellé |
| 6 | Démarrer `keycloak` ; import du realm `infra/keycloak/realm-kimoko.json` (clients, flux, politique de mot de passe, MFA conditionnelle, thème) | Connexion d'un compte de test en `staging` |
| 7 | Exécuter `migrate` (deux bases) | `alembic current` = `head` sur les deux arbres |
| 8 | Démarrer `clamav` (et `freshclam`) | Signatures à jour |
| 9 | Démarrer `api`, workers, `public-api`, `portal`, `web`, `proxy` | `ready` sur toutes les sondes |
| 10 | `kimoko bootstrap --main-org-slug … --admin-email … --hosting-country …` (`--main-org-name` facultatif) : organisation principale, premier `org_admin` (et `visitor`), premier `platform_operator`, compte Keycloak créé ou relié par e-mail et placé dans `mfa-required`, entrée de la chaîne `platform` (à partir d'E2). Idempotente ; code 1 si une autre organisation principale existe | Connexion de l'administrateur, MFA demandée |
| 11 | `kimoko bootstrap-canary` (prod) : organisation canari et ses chaînes (SEC-19). Disponible en `dev` et `staging` dès E11.8 ; refusée en `prod` jusqu'à E15.6 (sonde quotidienne), ADR 0082 | Sonde canari verte |
| 12 | Configurer la réplication MinIO vers le site secondaire, pgBackRest, restic ; première sauvegarde complète | Rapport de sauvegarde, test de restauration à blanc |
| 13 | Démarrer la supervision ; vérifier les alertes (envoi d'une alerte de test) | Alerte reçue |

Chaque étape est journalisée dans le registre d'exploitation de l'instance (`docs/runbooks/registre-installation.md`, hors données sensibles).

---

## 10. Proxy (Caddy)

Fichier : `infra/caddy/Caddyfile`.

| Domaine / chemin | Destination | Particularités |
|---|---|---|
| `app.<domaine>/api/*` | `api` (répartition sur 2 réplicas) | `Cache-Control: no-store`, corps max 2 Mio, délai 60 s (aperçu inclus) |
| `app.<domaine>/*` | `web` | Fichiers statiques ; `index.html` sans cache, ressources versionnées en cache long ; service worker sans cache |
| `portail.<domaine>/public/v1/*`, `/oai` | `public-api` | Cache HTTP (`s-maxage=300`), en-tête `Surrogate-Key`, limitation de débit |
| `portail.<domaine>/*` | `portal` | Cache des pages SSR (`s-maxage=300`) prévu ; aucun cache tant qu'aucune purge n'est déployée, les pages répondent `private, no-cache, no-store` ([ADR 0078](adr/0078-portail-sans-cache-et-adresse-du-visiteur.md)) |
| `auth.<domaine>/*` | `keycloak` | Seulement les chemins publics du realm (`/realms/kimoko/…`) ; `/admin` bloqué |
| `files.<domaine>/*` | `minio` | Seulement les requêtes signées (URL présignées) ; pas de liste de buckets |

Fonctions assurées :
- TLS automatique (ACME) ou certificats de l'hébergeur ; redirection HTTP → HTTPS ; HSTS.
- En-têtes de sécurité de `SECURITY_MODEL.md` §13.4 (CSP distincte pour la PWA et le portail).
- Limitation de débit par IP (module dédié) en complément des limites applicatives.
- Purge du cache par clé de publication : point de purge interne appelé par `worker-publisher` (réseau interne uniquement) 🔷 DEP-09. Aucun cache n'est encore déployé dans le proxy : sans `PUBLIC_CACHE_PURGE_URL`, le publisher journalise la purge sans l'envoyer ; un échec de purge ne fait pas échouer la publication (ADR 0071).
- Journaux d'accès JSON, sans chaîne de requête pour `/api/*` (les paramètres de recherche peuvent contenir des termes sensibles) 🔷 DEP-10.
- Compression `zstd`/`gzip`.

---

## 11. Stockage objet (MinIO)

### 11.1 Buckets

| Bucket | Object Lock | Versionnement | Rétention | Accès (utilisateurs de service) |
|---|---|---|---|---|
| `working` | non | non | Purge des téléversements abandonnés (7 j) et des originaux d'imports rejetés (30 j) par règles de cycle de vie | `svc-private` (lecture, écriture) |
| `archive` | **oui** | oui (requis) | **GOVERNANCE**, posée sur chaque objet à l'écriture, échéance à 100 ans 🔷 DEP-11 | `svc-private` (lecture, écriture **sans** `s3:BypassGovernanceRetention` ni `s3:DeleteObject`) ; `svc-orphan-sweeper` (suppression avec contournement, utilisée seulement par `storage.orphan_sweep`) |
| `derivatives` | non | non | — | `svc-private` |
| `public` | non | non | — | `svc-public-writer` (écriture, suppression) ; `svc-public-reader` (lecture) |
| réplique d'`archive` (`KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA`, E13.3) | oui | oui | identique à `archive` | `svc-fixity-reader` (lecture seule, `storage.fixity_sweep`, ADR 0092) ; ni `svc-private` ni aucun autre compte applicatif. Compte créé par `infra/minio/init.sh` seulement si le bucket est nommé |

Politiques dans `infra/minio/policies/*.json`, une par utilisateur de service ; aucune politique anonyme (les objets publics sont servis par URL présignée courte ou redirection depuis `public-api`) 🔷 DEP-12.

### 11.2 Réplication et vérification

- **Réplication de site** MinIO vers le site secondaire (réplique avec Object Lock identique) ; retard surveillé (`storage.replication_monitor`).
- **restic** hebdomadaire du contenu `archive` (et du dépôt pgBackRest) vers le stockage hors site, chiffré, avec vérification `restic check --read-data-subset` mensuelle.
- **Fixité** : `storage.fixity_sweep` vérifie chaque copie (principale, réplique, hors site par échantillonnage) ; 100 % des objets `archive` en 30 jours. Réalisation E13.2a (ADR 0092) : principale et réplique (si configurée), `ceil(N/30)` pages par jour et par copie, les moins récemment vérifiées d'abord ; la copie hors site arrive avec E13.3. Un échec envoie une notification aux `org_admin` et `archivist` et écrit une ligne `error` `fixity_alert` (identifiants seulement) pour l'alerte de supervision. Vérification ciblée : `kimoko storage fixity-sweep --org <slug> [--copy primary|replica] [--page <id> | --all]` (code 1 si une page n'est pas intacte).

### 11.3 Capacité

Alerte à 70 % d'occupation, critique à 85 % ; l'extension de capacité ne nécessite aucune migration de données (ajout de disques ou de pool).

---

## 12. Base de données (PostgreSQL)

| Sujet | Règle |
|---|---|
| Version | PostgreSQL 16 ; extensions `pgcrypto`, `unaccent`, `pg_trgm`, `btree_gist` (+ `pgvector` en phase 2) |
| Bases | `kimoko_private`, `kimoko_public`, `keycloak` (même instance en pilote, rôles distincts) |
| Paramètres | `shared_buffers` ≈ 25 % de la RAM allouée, `effective_cache_size` ≈ 70 %, `work_mem` 32 Mo, `max_connections` 200, `wal_level=replica`, `archive_mode=on` (pgBackRest), `log_min_duration_statement=500ms` (sans paramètres de requête), `password_encryption=scram-sha-256`, `ssl=on` en prod |
| Pool de connexions | Pool applicatif SQLAlchemy par processus (taille 10 par réplica d'API, 5 par worker) ; PgBouncer non requis en pilote 🔷 DEP-13 |
| Accès réseau | `pg_hba.conf` : `scram-sha-256`, chaque rôle limité à sa base et au réseau du service qui l'utilise |
| Maintenance | `autovacuum` actif ; `VACUUM ANALYZE` hebdomadaire planifié ; surveillance de la croissance de `audit_log`, `page_text`, `outbox_event` |
| Migrations | Conteneur `migrate` avant chaque démarrage de version ; jamais par l'API (`DATABASE_DESIGN.md` §20) |

---

## 13. Identité (Keycloak) et clés (OpenBao)

### 13.1 Keycloak

- Realm `kimoko` versionné dans `infra/keycloak/realm-kimoko.json` (sans secrets ; secrets injectés à l'import).
- Clients : `kimoko-web` (public, PKCE, URI de redirection exactes), `kimoko-api` (bearer-only), `kimoko-admin` (confidentiel, rôles d'administration Keycloak limités à `manage-users` restreint).
- Flux : vérification de l'e-mail, politique de mot de passe, protection contre la force brute, MFA (TOTP, WebAuthn) **requise** par flux conditionnel pour les groupes correspondant aux rôles sensibles 🔷 DEP-14 (la vérification finale reste applicative, SEC-01). Mise en œuvre (H-27, ADR 0015) : flux `kimoko browser`, niveaux `acr.loa.map` `pwd` = 1 et `mfa` = 2, groupe `mfa-required` (rôle de realm de même nom, sans permission), WebAuthn s'il est enregistré sinon OTP enrôlé à la connexion, mappeur `amr` sur `kimoko-web`.
- Fournisseurs d'identité des établissements ajoutés par configuration (procédure `docs/runbooks/ajout-idp.md`).
- Console d'administration non exposée publiquement.
- Base `keycloak` sauvegardée avec PostgreSQL.

### 13.2 OpenBao

- Mode serveur, stockage intégré (Raft mono-nœud en pilote), TLS.
- Descellement manuel (Shamir 2 sur 3) après chaque redémarrage de l'hôte : procédure et liste des porteurs dans `docs/runbooks/descellement-openbao.md`. Tant qu'OpenBao est scellé, `api` répond `503` sur `/ready` et les opérations nécessitant une clé sont refusées.
- Moteur `transit` : une clé `org-<id>` par organisation (créée par le service à la création de l'organisation), rotation annuelle (`transit/keys/org-<id>/rotate`).
- Instantané chiffré quotidien vers le dépôt de sauvegarde ; restauration testée trimestriellement en `staging`.

---

## 14. Intégration et livraison continues

### 14.1 Flux de travail (`.github/workflows/`)

| Fichier | Déclencheur | Étapes |
|---|---|---|
| `backend.yml` | PR, branche principale | `uv sync --frozen` ; `ruff` ; `mypy --strict` ; `import-linter` ; `check_module_boundaries.py` ; tests unitaires ; tests d'intégration, d'invariants et de sécurité (Testcontainers) ; migrations `upgrade head` → `downgrade base` → `upgrade head` sur les deux bases ; snapshot OpenAPI ; Schemathesis |
| `frontend.yml` | PR, branche principale | `pnpm install --frozen-lockfile` ; ESLint ; Prettier ; `tsc` ; Vitest ; construction de `web` et `portal` ; axe-core sur les composants |
| `e2e.yml` | Nuit + avant fusion d'un epic | Compose complet ; Playwright parcours P1–P12 ; canaris de bout en bout |
| `images.yml` | PR | `make images` : construction des quatre images, sans publication (ADR 0012) |
| `security.yml` | PR + quotidien | `pip-audit`, `pnpm audit`, gitleaks, Trivy (dépendances et images), vérification `.env.example` ↔ configuration |
| `release.yml` | Étiquette `v*` | Construction des 4 images, SBOM, analyse Trivy, signature des images (cosign) 🔷 DEP-15, publication dans le registre, notes de version |

Règles :
- La branche principale est protégée : fusion seulement si tous les contrôles obligatoires sont verts et après revue.
- Aucune étape de CI n'accède aux environnements `staging` / `prod` ni à des données réelles.
- Étapes reportées par l'ADR 0012 et ajoutées par la tâche qui crée leur objet : Schemathesis (E1), axe-core (E4.7), `e2e.yml` (E4), Trivy (tâche de durcissement des images, au plus tard E15), SBOM et cosign (`release.yml`, E15).
- Les modèles lourds (Whisper, Tesseract) utilisent des versions « tiny » en CI ; les tests réels sont marqués `slow` et exécutés la nuit.

### 14.2 Registre d'images

Registre privé hébergé dans le pays (ou registre de l'hébergeur) ; en dernier recours GitHub Container Registry pour `dev`/CI seulement 🔷 DEP-16. Les serveurs `staging`/`prod` tirent les images par **empreinte**.

---

## 15. Mise en production et retour arrière

### 15.1 Versionnement

Version sémantique de la plateforme (`MAJEUR.MINEUR.CORRECTIF`) ; une version = un ensemble cohérent d'images + migrations + contrats OpenAPI. Le portail et la PWA affichent la version dans « À propos ».

### 15.2 Procédure de mise à jour

| Étape | Action |
|---|---|
| 1 | Version étiquetée, images construites, signées, analysées |
| 2 | Déploiement en `staging` ; recette (parcours P1–P12 automatisés + vérifications manuelles) ; test de migration sur une copie récente anonymisée de la base de production |
| 3 | Annonce de la fenêtre de maintenance (si migration non triviale) |
| 4 | Sauvegarde complète à jour vérifiée (pgBackRest `backup --type=incr` + vérification) |
| 5 | Mode maintenance : la PWA bascule en lecture seule (bannière), les workers terminent leurs tâches (`stop_grace_period`) |
| 6 | `migrate` avec la nouvelle image |
| 7 | Redémarrage progressif : workers, puis `api`, `public-api`, `portal`, `web` |
| 8 | Vérifications : sondes `ready`, tests de fumée automatisés (connexion, lecture d'une page archivée, aperçu d'archivage sur l'organisation canari, recherche publique), vérification de la chaîne d'audit |
| 9 | Fin de maintenance ; surveillance renforcée 24 h |

Mises à jour sans migration : redémarrage progressif des réplicas, sans interruption.

### 15.3 Retour arrière

- **Sans migration** : redéploiement des images précédentes (par empreinte).
- **Avec migration réversible** : `alembic downgrade` vers la révision précédente, puis images précédentes.
- **Migration non réversible** (exception documentée par ADR) : restauration PITR à l'instant précédant la migration ; les opérations effectuées entre-temps sont perdues → ces migrations exigent une fenêtre de maintenance sans écriture.
- **Retour à une image `kimoko-web` antérieure à E14.1** (sans `sw.js`) : les postes déjà équipés garderaient la version retirée, servie par leur cache. Livrer alors un `sw.js` d'arrêt, qui s'active aussitôt, vide les caches et se désinscrit.
- Une page archivée après une mise à jour ne doit **jamais** être perdue par un retour arrière : en cas de doute, on corrige en avant plutôt que de restaurer 🔷 DEP-17.

---

## 16. Sauvegardes et restauration

### 16.1 Politique ✅ (trois copies dont une hors site)

| Donnée | Méthode | Fréquence | Rétention | Destination |
|---|---|---|---|---|
| PostgreSQL (toutes les bases) | pgBackRest : complète hebdomadaire, différentielle quotidienne, **WAL en continu** | continu / quotidien / hebdo | 35 jours | Dépôt pgBackRest au site secondaire + copie restic hors site |
| Objets `archive` | Réplication de site MinIO (temps réel) + restic | continu / hebdo | Illimitée (Object Lock sur la réplique) ; restic : 12 hebdomadaires, 24 mensuelles, annuelles illimitées | Site secondaire + hors site |
| Objets `working`, `derivatives` | Réplication de site | continu | Selon le cycle de vie | Site secondaire |
| Bucket `public` | Non sauvegardé : **reconstructible** (`publisher rebuild`, voir §16.3) | — | — | — |
| OpenBao | Instantané chiffré | quotidien | 90 jours | Dépôt de sauvegarde + hors site |
| Configuration (`infra/`, realm) | Dépôt Git | à chaque modification | Historique Git | — |
| Secrets et clés de sauvegarde | Coffre hors ligne | à chaque rotation | — | Hors hôte |

### 16.2 Objectifs

| Objectif | Valeur pilote |
|---|---|
| RPO (perte de données maximale) | ≤ 5 minutes pour la base (WAL continu) ; ≈ 0 pour les objets archivés (réplication temps réel) 🔷 DEP-18 |
| RTO (durée de rétablissement) | ≤ 8 heures pour une restauration complète sur une machine vierge |

### 16.3 Tests

- **Mensuel (automatisé en `staging`)** : restauration PostgreSQL (PITR) + MinIO sur environnement vierge, puis `kimoko audit verify` sur toutes les chaînes, vérification d'intégrité complète d'un échantillon, `publisher rebuild` et comparaison.
- **Reconstruction de la zone publique** (ADR 0073) : `docker compose exec worker-publisher kimoko publisher rebuild --org <slug>` (le conteneur `worker-publisher` est le seul à porter les identifiants d'écriture publics). Code de sortie 0 : complète ; 1 : une publication refusée (`mismatch`, `source_missing`, `archived_files_not_intact`…), les autres sont refaites ; 2 : erreur de configuration ou slug inconnu. Aucune publication ne tourne pendant l'opération (verrou d'organisation).
- **Trimestriel** : restauration d'OpenBao depuis instantané et descellement par deux porteurs.
- **Annuel** : exercice complet de reprise après sinistre à partir du seul hors site, chronométré, compte rendu dans `docs/runbooks/`.
- **Export** : vérification d'un export de document scellé avec `verify_export.py` hors plateforme.

Une sauvegarde non testée est considérée comme **inexistante** : l'âge du dernier test de restauration réussi est une métrique alertée.

### 16.4 Après une restauration de la base : purge des orphelins coupée

Une base restaurée à un instant antérieur ne connaît plus les pages archivées depuis : leurs objets ressemblent à des orphelins, et `storage.orphan_sweep` les **détruirait** (ADR 0037).

1. Mettre `ORPHAN_SWEEP_ENABLED=false` et `WORKING_PURGE_ENABLED=false` **avant** de redémarrer les workers.
2. Réconcilier la base et le bucket `archive` (retrouver les objets sans ligne `file_object` plus récents que le point de restauration).
3. Ne réactiver la purge qu'une fois cet écart expliqué.

La limite de 100 orphelins par passage n'est qu'un filet : sous ce nombre, elle n'arrête rien.

---

## 17. Supervision et alertes

### 17.1 Pile

OpenTelemetry (traces, métriques) → Prometheus ; journaux → Loki (via promtail) ; tableaux de bord Grafana ; alertes Alertmanager par e-mail (et SMS ou messagerie si disponible) aux personnes d'astreinte désignées. Tableaux de bord versionnés dans `infra/observability/grafana/`.

### 17.2 Tableaux de bord

| Tableau | Contenu |
|---|---|
| Vue d'ensemble | Disponibilité des services, erreurs 5xx, latence p95 par endpoint, utilisateurs actifs |
| Pilote | Pages archivées (cumul, par organisation), utilisateurs actifs sur 30 jours, publications, recherches et taux de clic du premier résultat — critères de passage à la phase 2 (500 pages, 30 utilisateurs) |
| Files de tâches | Longueur et âge par file, échecs, durée des tâches OCR / conversion / publication |
| Outbox | Événements en attente, âge du plus ancien, événements en échec |
| Publication | Campagnes, taux `failed` / `uncertain` par règle, publications actives, signalements ouverts |
| Intégrité et sauvegardes | Dernière vérification de chaîne d'audit, échecs de fixité, couverture de fixité sur 30 jours, retard de réplication, âge de la dernière sauvegarde et du dernier test de restauration |
| Infrastructure | CPU, mémoire, disques, occupation MinIO, connexions PostgreSQL, état OpenBao (scellé / descellé), certificats |

### 17.3 Alertes

| Alerte | Condition | Sévérité |
|---|---|---|
| Rupture de chaîne d'audit | `audit.verify_chain` en échec | **Critique** |
| Échec de fixité | Au moins un `FixityFailed` | **Critique** |
| Canari détecté en public | Sonde SEC-19 positive | **Critique** |
| OpenBao scellé | Statut scellé > 5 min | **Critique** |
| Sauvegarde trop ancienne | Dernière sauvegarde PostgreSQL réussie > 26 h ou WAL non archivé > 15 min | Élevée |
| Réplication en retard | Retard MinIO > 1 h | Élevée |
| Test de restauration trop ancien | > 35 jours | Élevée |
| Outbox bloquée | Événement non dispatché > 10 min, ou événement en échec définitif | Élevée |
| File `ingest` saturée | Âge du plus ancien travail > 2 h | Moyenne |
| Taux d'erreurs 5xx | > 1 % sur 5 min | Élevée |
| Latence | p95 API privée > 1 s sur 15 min ; recherche publique p95 > 1 s | Moyenne |
| Disque / stockage | > 70 % (moyenne), > 85 % (élevée) | Moyenne / Élevée |
| Certificat | Expiration < 14 jours | Moyenne |
| Signatures antivirus | Plus anciennes que 48 h | Moyenne |
| Taux `uncertain` anormal | > 30 % des contrôles sur 24 h | Information |

Chaque alerte critique renvoie vers son runbook (§20).

---

## 18. Journaux techniques

| Règle | Détail |
|---|---|
| Format | JSON sur la sortie standard (`structlog`), champs : horodatage, niveau, service, `request_id`, `organization_id` (identifiant seulement), `user_id`, événement, durée |
| Contenu interdit | Contenu documentaire, titres, noms de personnes concernées, e-mails, jetons, secrets, corps de requête ou de réponse, chaînes de requête de recherche (SEC-06, DEP-10) |
| Collecte | promtail → Loki |
| Conservation | 30 jours |
| Accès | Exploitant technique et personnes d'astreinte ; journal d'accès à Grafana |
| Distinction | Le journal métier (`audit_log`) est en base, chaîné, conservé sans limite ; il n'est jamais exporté vers Loki |

---

## 19. Tâches planifiées

Planifiées par Procrastinate (tâches périodiques) dans les workers, en heure UTC ; aucune tâche cron sur l'hôte pour la logique applicative.

| Tâche | Fréquence | Worker |
|---|---|---|
| `core.dispatch_outbox` | Toutes les 2 s + `NOTIFY` | default (file `outbox`) |
| `audit.verify_chain` | Quotidienne, 02:00 | default |
| `storage.fixity_sweep` | Quotidienne, 03:00 (`ceil(N/30)` pages par copie, verrou `storage.fixity_sweep`, `FIXITY_SWEEP_ENABLED`, ADR 0092) | default (file `fixity`) |
| `storage.orphan_sweep` | Quotidienne, 04:00 | default (file `fixity`) |
| `storage.working_purge` | Quotidienne, 04:30 | default (file `fixity`) |
| `storage.replication_monitor` | Horaire | default (file `fixity`) |
| `publication.expire_due` | Quotidienne, 00:15 | publisher |
| `publication.collect_incoming_reports` | Toutes les 5 min (ARCH-07) | publisher |
| `identity.cleanup_invitations` | Quotidienne, 01:00 | default |
| `core.purge_outbox`, `core.purge_processed_events` | Quotidiennes, 01:30 et 01:45 | default |
| `core.retry_stalled_jobs` | Chaque minute | default |
| `core.purge_idempotency_keys` | Quotidienne, 01:15 | default |
| `archiving.expire_exports` | Quotidienne, 01:20 (ADR 0093) | default (file `fixity`) |
| `identity.cleanup_notifications` | Quotidienne, 01:05 | default |
| Purge (`upload`) | Quotidienne | default |
| Sonde canari (SEC-19) | Quotidienne + après chaque mise à jour | default |

Tâches d'infrastructure (hors application, planifiées par leurs outils) : pgBackRest, restic, `freshclam`, renouvellement des certificats, instantanés OpenBao.

---

## 20. Exploitation courante et runbooks

Répertoire `docs/runbooks/` (en français). Chaque runbook : symptômes, impact, diagnostic, actions, vérification, communication.

| Runbook | Situation |
|---|---|
| `restauration-complete.md` | Reprise après sinistre sur machine vierge |
| `restauration-pitr.md` | Retour à un instant précis de la base |
| `incident-integrite.md` | Rupture de chaîne d'audit ou échec de fixité |
| `fuite-publique.md` | Canari détecté ou signalement de fuite : suspension, `publisher rebuild`, analyse |
| `descellement-openbao.md` | Redémarrage de l'hôte, perte d'un porteur |
| `rotation-cles.md` | Rotation annuelle des KEK |
| `rotation-secrets.md` | Mots de passe, clés MinIO, HMAC |
| `effacement-cryptographique.md` | Exécution technique d'un retrait H-02 avec destruction de clé |
| `compte-compromis.md` | Désactivation, révocation des sessions, revue du journal |
| `appareil-perdu.md` | Révocation des sessions d'un utilisateur de terrain |
| `ajout-idp.md` | Fédération d'un établissement |
| `ajout-organisation.md` | Création d'une organisation et de son premier administrateur |
| `mise-a-jour.md` | Procédure §15.2 |
| `saturation-ingest.md` | File OCR / conversion saturée |
| `outbox-bloquee.md` | Événements non distribués ou en échec |
| `registre-installation.md` | Registre des opérations d'installation de l'instance |

Mises à jour de sécurité : correctifs critiques sous 48 h, autres sous 7 jours (SEC §18). Fenêtre de maintenance habituelle annoncée aux organisations.

---

## 21. Environnement de développement

### 21.1 Prérequis

Docker et Docker Compose récents, `make`, `uv`, Node.js 22 et `pnpm`. Aucune autre installation locale (PostgreSQL, MinIO, Keycloak… tournent en conteneurs).

### 21.2 Cibles `make` (rappel de `CLAUDE.md` §8)

| Cible | Effet |
|---|---|
| `make dev` | Démarre la stack de développement complète (avec Keycloak, OpenBao dev, MinIO, ClamAV, supervision optionnelle via `PROFILE=obs`) |
| `make down` | Arrête la stack (conserve les volumes) |
| `make reset-dev` | Détruit les volumes de développement et réinitialise (refusé si `KIMOKO_ENVIRONMENT` ≠ `dev`) 🔷 DEP-19 |
| `make migrate` | Migrations des deux bases |
| `make seed` | `kimoko seed-dev` : pour l'instant, l'organisation canari seulement (ADR 0082) ; le jeu complet (deux organisations, tous les rôles, documents dans tous les états, canaris) reste à réaliser |
| `make canary` | `kimoko bootstrap-canary` dans le conteneur `api` (défauts `--slug canari --name "Organisation canari"`) : organisation canari, idempotente, refusée en `test` et `prod` (ADR 0082) |
| `make test`, `make test-fast`, `make test-invariants` | Tests |
| `make lint`, `make format` | Qualité |
| `make openapi` | Contrats et clients générés |
| `make e2e` | Playwright sur la stack complète |
| `make ci` | Ce que la CI exécute |
| `make images` | Construction locale des quatre images |

### 21.3 Comptes de développement

Le realm de développement contient un compte par rôle (`author@dev.local`, `archivist@dev.local`, …) avec mot de passe documenté dans `infra/compose/README.md` ; ces comptes n'existent **que** dans le realm de développement (import distinct de celui de production) 🔷 DEP-20.

Les e-mails envoyés en développement (liens de première connexion des comptes invités) arrivent dans la boîte locale `smtp-relay` (Mailpit), lisible sur `https://mail.kimoko.localhost` ; ils ne sortent jamais du poste (ADR 0019).

---

## 22. Montée en charge après le pilote

Sans changer le découpage en modules ni la séparation des zones (`ARCHITECTURE.md` §18) :

| Besoin | Évolution |
|---|---|
| Isolation renforcée | Instances PostgreSQL et MinIO **séparées** pour la zone publique |
| Lecture | Réplicas PostgreSQL en lecture pour la recherche ; plusieurs réplicas `public-api` |
| Volume | Partitionnement `HASH (organization_id)` des grandes tables ; MinIO distribué (codage d'effacement) |
| Traitements | Plusieurs `worker-ingest`, workers OCR / embeddings sur GPU (phase 2) |
| Recherche | OpenSearch derrière `SearchBackend` (ADR) |
| Diffusion | CDN pour le portail (hébergé dans le pays ou équivalent souverain) |
| Orchestration | Kubernetes et bus d'événements (remplacement du dispatcher de l'outbox) en phase 4 seulement (E42), par ADR |
| Haute disponibilité | Basculement PostgreSQL (réplication synchrone vers le site secondaire), OpenBao en grappe |

---

## 23. Précisions DEP-xx

À reporter dans un ADR (`docs/adr/`) au moment de l'epic concerné.

| ID | Précision | Raison |
|---|---|---|
| DEP-01 | Estimation du volume archivé (~25 Mo / page) | Dimensionner le stockage du pilote ; à réviser avec le fonds réel |
| DEP-02 | Nom de domaine dédié aux URL présignées | Isoler les fichiers des origines applicatives (CSP, cookies) |
| DEP-03 | SBOM CycloneDX par version | Traçabilité des dépendances |
| DEP-04 | Sonde de santé des workers (fichier de battement ou endpoint interne) : retenu = fichier `/tmp/kimoko-worker-heartbeat` réécrit toutes les 5 s sur la boucle d'événements, lu par `kimoko worker-healthcheck` (échec au-delà de 30 s) | Détecter un worker bloqué |
| DEP-05 | Mise à jour des signatures ClamAV par un conteneur `freshclam` seul à avoir un accès sortant | `clamav` et `worker-ingest` restent sans sortie |
| DEP-06 | Seule sortie de la zone privée : relais SMTP | Notifications par e-mail |
| DEP-07 | Secrets uniquement par fichiers montés en `staging`/`prod` | Éviter les fuites par l'environnement des processus |
| DEP-08 | Répertoire `/etc/kimoko/secrets/` en `0400` monté via `secrets` Compose | Emplacement unique et protégé |
| DEP-09 | Point de purge du cache interne, appelé par le publisher | Retrait effectif immédiat (H-23) |
| DEP-10 | Pas de chaîne de requête dans les journaux d'accès de l'API privée | Les termes de recherche peuvent être sensibles |
| DEP-11 | Rétention GOVERNANCE posée par objet, échéance 100 ans | Object Lock exige une échéance ; « illimitée » du dossier traduite ainsi |
| DEP-12 | Aucune politique anonyme sur le bucket `public` | Tout accès passe par `public-api` (journalisation, limites, retrait immédiat) |
| DEP-13 | Pas de PgBouncer en pilote | Nombre de connexions faible ; à réévaluer à la montée en charge |
| DEP-14 | MFA requise par flux conditionnel Keycloak pour les rôles sensibles | Complète la vérification applicative (SEC-01) |
| DEP-15 | Signature des images (cosign) | Garantir que `prod` exécute les images construites par la CI |
| DEP-16 | Registre d'images hébergé dans le pays | Souveraineté ✅ |
| DEP-17 | Corriger en avant plutôt que restaurer si des pages ont été archivées après une mise à jour | Ne jamais perdre une page archivée |
| DEP-18 | RPO ≤ 5 min (base), ≈ 0 (objets archivés) ; RTO ≤ 8 h | Objectifs mesurables pour les tests de restauration |
| DEP-19 | `make reset-dev` refusé hors `dev` | Empêcher une destruction de données par erreur |
| DEP-20 | Comptes de test uniquement dans le realm de développement | Aucun compte connu en production |
