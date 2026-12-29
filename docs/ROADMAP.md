# ROADMAP.md — Plan d'implémentation par phases, epics et tâches

> **Projet** : Kimoko, plateforme de mémoire, de recherche et de connaissances (archivage, publication contrôlée, patrimoine de connaissances).
> **Dérivé de** : `docs/dossier-technique.md` (§10, §12) et du document global (§2.10, phases, critère de passage) ; aligné sur `ARCHITECTURE.md` (§ découpage par epic, ADR), `DATABASE_DESIGN.md` (§19, §23), `API_SPECIFICATION.md` (§14), `SECURITY_MODEL.md` et `DEPLOYMENT.md`.
> **Règles de travail** : `CLAUDE.md` (§ workflow, définition de « terminé »).
> **Statut** : référence du plan. Les critères d'acceptation ne se modifient que par une PR qui met à jour ce fichier, avec l'accord de Gael (ou un ADR si le changement touche l'architecture).

---

## 0. Comment utiliser ce fichier

Ce fichier dit **quoi construire, dans quel ordre, et comment savoir que c'est fini**. Il ne dit pas comment l'écrire : les fichiers spécialisés du pack le disent.

Avant chaque tâche, Claude Code :

1. Identifie la **prochaine tâche non terminée** dans l'ordre de ce fichier (§3). Ne jamais sauter une tâche sans instruction explicite.
2. Relit la ligne de la tâche, la colonne **Références** et les **critères d'acceptation** de l'epic.
3. Lit les sections du pack citées en références (et les précisions ARCH, DOM, DB, API, SEC, DEP associées).
4. Applique le workflow de `CLAUDE.md` : une tâche = une branche = une PR, titre `[E5.4] …`, description en français, divergences signalées.
5. Coche la tâche seulement quand la **définition de « terminé »** de `CLAUDE.md` est remplie **et** que les critères de l'epic qui la concernent sont couverts par des tests.

Une tâche trop grosse pour une PR (< 600 lignes de diff hors fichiers générés) se découpe en sous-tâches `E5.4a`, `E5.4b`, … dans la même branche d'epic. Le découpage est annoncé dans la PR, pas inscrit dans ce fichier.

### 0.1 Légende

| Marqueur | Sens |
|---|---|
| **P1…P12** | Parcours utilisateur du document global (rappelés dans `DOMAIN_MODEL.md`) |
| **R1…R21** | Règles métier |
| **INV-1…INV-12** | Invariants techniques (`CLAUDE.md` §3) |
| **H-01…H-24** | Hypothèses du dossier technique (ADR 0001) |
| **ARCH-, DOM-, DB-, API-, SEC-, DEP-** | Précisions ajoutées par les fichiers du pack |
| 🔷 **ROAD-xx** | Précision ajoutée par ce fichier (liste en §11) |
| 🎬 | Démonstration de fin d'epic |
| ⛔ | Critère bloquant : l'epic n'est pas terminé tant qu'il échoue |

---

## 1. Principes du plan

1. **Ordre strict en phase 1.** Chaque epic dépend des précédents. Le parallélisme n'est permis que là où §3.2 l'indique, et seulement si plusieurs personnes ou sessions travaillent en même temps.
2. **Le cœur d'abord.** Archiver une page de façon fiable (E5) vaut plus que tout le reste. Tant qu'E5 n'est pas terminé, aucune fonctionnalité de publication, de recherche ou d'interface secondaire n'est commencée.
3. **Invariants testés au moment où ils naissent.** Un invariant est couvert par un test dans `tests/invariants/` dans l'epic qui crée la règle, pas plus tard (tableau §8).
4. **Chaque epic se termine par une démonstration** 🎬 exécutable sur la stack de développement (`make dev` puis `make seed`), et par des critères d'acceptation vérifiés autant que possible par des tests automatisés.
5. **Rien de la phase 2 en phase 1.** Les tables (`DATABASE_DESIGN.md` §19) et endpoints (`API_SPECIFICATION.md` §14) réservés ne sont pas créés. Le code de phase 1 ne doit pas non plus empêcher la phase 2 (interfaces `SearchBackend`, `TimestampAuthority`, colonne `audience`, etc.).
6. **Pas de donnée réelle avant E13 et E15 terminés** pour la partie « production » : sauvegardes testées, OpenBao en place (SEC-05), MFA (SEC-01, DEP-14), revue de sécurité. Le pilote peut commencer sur `staging` avec des données de démonstration.
7. **Une divergence découverte en cours de route** (entre ce plan et un autre fichier du pack) est signalée dans la PR et corrigée par une PR documentaire, conformément à `CLAUDE.md` §2.2.

---

## 2. Vue d'ensemble

### 2.1 Les quatre phases

| Phase | Objectif | Epics | Critère d'entrée | Critère de sortie |
|---|---|---|---|---|
| **1 — Noyau (MVP pilote)** | Archiver, sceller, importer, publier sous contrôle, consulter, chercher en plein texte, administrer, travailler hors connexion | E0 → E15 | — | §5 : parcours P1–P12 en e2e, invariants et canaris verts, critères du pilote mesurables |
| **2 — Recherche relationnelle, patrimoine de connaissances, immersion individuelle** | Recherche par le sens, couche IA, fiches et relations, validation graduée, immersion individuelle | E20 → E26 | **500 pages archivées et 30 utilisateurs actifs** (doc global) + décision de Gael | À fixer au démarrage de la phase (§6.3) |
| **3 — Transmission, veille, immersion collaborative, laboratoire d'idées** | Parcours d'apprentissage, veille, immersion à plusieurs, laboratoire d'idées assisté | E30 → E36 | Phase 2 stabilisée + décision de Gael | À fixer |
| **4 — Découverte de l'inconnu et décision** | Pistes nouvelles à partir du graphe, scénarios de décision sourcés, passage à l'échelle | E40 → E42 | Phase 3 stabilisée + décision de Gael | À fixer |

### 2.2 Jalons de la phase 1 🔷 ROAD-01

Les jalons regroupent les epics en étapes montrables à Gael et au partenaire du pilote.

| Jalon | Atteint après | Ce qu'on peut montrer |
|---|---|---|
| **J0 — Socle** | E0, E1, E2 | Stack démarrée, connexion Keycloak, organisations isolées, journal chaîné vérifiable |
| **J1 — Archivage fiable** | E3, E4, E5 | Créer un document, rédiger des pages, les archiver en PDF/A scellé, prouver qu'on ne peut plus les modifier |
| **J2 — Fonds privé complet** | E6, E7, E8, E9 | Importer un fichier, sceller un document, corriger par erratum, retrouver une page par un mot |
| **J3 — Publication contrôlée** | E10, E11, E12 | Autoriser une publication, voir les contrôles, consulter le portail public, retirer une publication |
| **J4 — Exploitable** | E13, E14 | Administration, vérification d'intégrité, restauration testée, export autonome, collecte hors connexion |
| **J5 — Pilote prêt** | E15 | Charge, sécurité, accessibilité, tableaux de bord des critères du pilote ; mise en production |

### 2.3 Graphe des dépendances (phase 1)

```text
E0 ─► E1 ─► E2 ─► E3 ─► E4 ─► E5 ─┬─► E6 ─► E9 ───────────────┐
                                  ├─► E7 (utilise E6 pour le texte des imports)
                                  └─► E8                       │
                         E5 + E8 ─► E10 ─► E11 ─► E12 ─────────┤
                                     E2 + E3 + E5 ─► E13 ──────┤
                                          E4 + E3 ─► E14 ──────┤
                                                               ▼
                                                              E15
```

Dépendances fortes (à respecter même en parallèle) :

| Epic | Dépend de | Raison |
|---|---|---|
| E1 | E0 | `core.db`, configuration, CI |
| E2 | E1 | Le journal et l'outbox portent `organization_id` et l'acteur |
| E3 | E2 | Les téléversements sont journalisés et déclenchent des événements (`UploadCompleted`) |
| E4 | E3 | Les blocs image, PDF et audio référencent des `file_object` |
| E5 | E4 | On archive des pages créées en E4 |
| E6 | E5 | La reconnaissance s'exécute sur les pages archivées (`PageArchived`) |
| E7 | E5, E6 | L'import produit des pages archivées et du texte reconnu |
| E8 | E5 | Le scellement suppose des pages archivées |
| E9 | E6 | La recherche lit `page_text` |
| E10 | E5, E8 | Le périmètre ne contient que des pages archivées (INV-3) ; les pages futures dépendent de l'état du document |
| E11 | E10 | Le publisher consomme `PublicationAuthorized` |
| E12 | E11 | Retirer suppose une copie publique |
| E13 | E2, E3, E5 | Intégrité du journal et des objets, export d'un document scellé (E8 souhaitable) |
| E14 | E3, E4 | Brouillons et téléversements repris |
| E15 | Tous | Recette |

---

## 3. Ordre d'exécution

### 3.1 Ordre de référence (une seule personne ou session)

`E0 → E1 → E2 → E3 → E4 → E5 → E6 → E7 → E8 → E9 → E10 → E11 → E12 → E13 → E14 → E15`

C'est l'ordre du dossier technique. Claude Code le suit par défaut.

### 3.2 Parallélisme permis (plusieurs personnes ou sessions) 🔷 ROAD-02

| Après | Peuvent avancer en parallèle | Condition |
|---|---|---|
| E5 terminé | E6, E8 | Pas de migration concurrente sur les mêmes tables ; les migrations se rebasent dans l'ordre de fusion |
| E6 terminé | E7, E9 | Idem |
| E5 terminé | Front de E14 (service worker, Dexie) | L'endpoint `/sync/drafts` (E14.3) attend la fin de E8 |
| E11 terminé | E12, E13.1–E13.2 | E13.3 (sauvegardes) peut commencer dès E3 côté `infra/` |

Règle : **une seule chaîne de migrations Alembic par base**. Deux PR qui ajoutent une migration se fusionnent l'une après l'autre ; la seconde refait `alembic revision` sur la tête à jour.

---

## 4. Phase 1 — Noyau (MVP pilote)

Format de chaque epic : objectif, couverture métier, tâches (avec références), 🎬 démonstration, critères d'acceptation, ADR à écrire.

---

### E0 — Fondations du dépôt et de l'infrastructure de développement

**Objectif** : un dépôt qui compile, se teste, se déploie en local et impose les règles d'architecture dès le premier commit.
**Couvre** : H-14, H-16 ; prépare tous les invariants.

| Tâche | Contenu | Références |
|---|---|---|
| E0.1 | Arborescence complète, `pyproject.toml` (uv, ruff, mypy strict, pytest, import-linter), `package.json` (pnpm workspaces), pre-commit (dont gitleaks), `Makefile` avec **toutes** les cibles de `DEPLOYMENT.md` §21.2, script `check_forbidden_names.py` (ancien nom du produit interdit) | `CLAUDE.md` §0, §6, §8 ; SEC-14 ; DEP-19 |
| E0.2 | `infra/compose/docker-compose.yml` dev : PostgreSQL (2 bases, 4 rôles, extensions, configurations FTS), MinIO (4 buckets, Object Lock sur `archive`, comptes de service), Keycloak (realm importé, comptes de test), OpenBao dev, ClamAV + `freshclam`, Caddy ; réseaux séparés dès le dev | `DEPLOYMENT.md` §5–§8, §11 ; `DATABASE_DESIGN.md` §2, §3 ; DEP-05, DEP-11, DEP-20 |
| E0.3 | `core` : config (secrets `*_FILE`), db (UnitOfWork asynchrone + `SET LOCAL`), ids (UUIDv7), clock, errors (`problem+json`), pagination, i18n, observabilité (`structlog`, OpenTelemetry, filtre des champs interdits) | `ARCHITECTURE.md` (module `core`) ; ARCH-03 ; SEC-06 ; DEP-07, DEP-08 ; `API_SPECIFICATION.md` (erreurs, pagination) |
| E0.4 | CI GitHub Actions : lint, types, contrats d'import, tests (Testcontainers), `alembic upgrade head` puis `downgrade base` sur les deux bases, gitleaks, construction des images | `DEPLOYMENT.md` (CI/CD) ; SEC-14 |
| E0.5 | ADR 0001 (H-01 à H-24), 0002 (stack), 0003 (séparation privée/publique), 0004 (monolithe modulaire), 0009 (nom du produit Kimoko) | `ARCHITECTURE.md` (ADR) |
| E0.6 🔷 ROAD-03 | Migration E0 de `DATABASE_DESIGN.md` §23 : rôles, bases, extensions, schémas, `french_unaccent`, fonctions `current_org()` / `current_app_user()`, trigger `trg_z_touch_updated_at`, convention d'ordre des triggers | `DATABASE_DESIGN.md` §23 ; DB-24, DB-25 |
| E0.7 | Commandes `kimoko` (squelette Typer) : `api`, `worker`, `public-api`, `migrate`, `seed-dev` (refus hors `dev`) | `CLAUDE.md` §8.2 ; `DATABASE_DESIGN.md` (seeds) |

🎬 `make dev && make migrate && make seed`, puis `curl` sur les deux endpoints de santé ; `make ci` vert en local ; une PR de test qui importe un module interne depuis un autre module est refusée par la CI.

**Critères d'acceptation**
- ⛔ `make dev` démarre tous les services ; `make test` passe ; `GET /api/v1/health` et `GET /public/v1/health` répondent 200.
- ⛔ La CI est verte et exécute migrations montantes **et** descendantes sur les deux bases.
- ⛔ `import-linter` et `check_module_boundaries.py` sont configurés avec les contrats de `ARCHITECTURE.md` ; un import interdit fait échouer la CI.
- `make reset-dev` refuse de s'exécuter si `KIMOKO_ENVIRONMENT` ≠ `dev` (DEP-19).
- Un journal émis avec un champ de contenu interdit est filtré (test du filtre, SEC-06).
- Un secret factice commité est détecté par gitleaks (SEC-14).
- `make lint` échoue si l'ancien nom du produit apparaît ailleurs que dans `CLAUDE.md` et l'ADR 0009 (`CLAUDE.md` §0).

---

### E1 — Identité, organisations, rôles, isolation

**Objectif** : chaque requête s'exécute dans le contexte d'une organisation, et une organisation ne voit jamais les données d'une autre.
**Couvre** : R21 ; INV-4 (droits appliqués avant tout accès), INV-5 (isolation) ; matrice des permissions.

| Tâche | Contenu | Références |
|---|---|---|
| E1.1 | Tables `organization`, `app_user`, `role` (+ données), `membership`, `membership_role`, `platform_role`, `processing_register` | `DATABASE_DESIGN.md` §23 (E1) ; DB-08 |
| E1.2 | Validation JWT Keycloak (PKCE côté front), provisionnement juste à temps, rattachement à l'organisation principale comme `visitor` ; contrôle MFA applicatif (`acr`/`amr`) pour les rôles sensibles | `SECURITY_MODEL.md` (authentification) ; SEC-01 ; DEP-14 |
| E1.3 | `TenantContext`, en-tête `X-Organization-Id`, `AccessPolicy` + matrice de permissions (33 permissions × 7 rôles, SECURITY_MODEL §5.3) ; objet `can` dans les réponses | `SECURITY_MODEL.md` (matrice, AccessPolicy) ; API-04 |
| E1.4 | RLS sur toutes les tables avec `organization_id` (`enable_tenant_rls(table)`), contexte de plateforme `app.platform_scope` | `DATABASE_DESIGN.md` (RLS) ; DB-02, DB-04 |
| E1.5 | Endpoints `/me`, membres, invitations, rôles ; protection du dernier administrateur ; commande `kimoko bootstrap` | `API_SPECIFICATION.md` (identité) ; API-02, API-05 |
| E1.6 | Front : connexion, choix de l'organisation active, écran « Membres » minimal | `ARCHITECTURE.md` (front-end) |

🎬 Deux organisations seedées ; un utilisateur de A se connecte, liste ses membres, tente de lire une ressource de B (404), tente une action d'administration sans MFA (403 `MFA_REQUIRED`).

**Critères d'acceptation**
- ⛔ Un utilisateur de l'organisation A ne voit **aucune** ligne de B, même en SQL direct avec `app_rw` et `app.current_org_id` = A (test d'invariant).
- ⛔ Une ressource de B demandée par A → 404 (jamais 403, API-02).
- Un nouveau compte libre est `visitor` de l'organisation principale.
- ⛔ `central_supervisor` ne lit aucune table de contenu.
- Un rôle sensible sans second facteur reçoit `403 MFA_REQUIRED` (SEC-01).
- Retirer le dernier administrateur d'une organisation → `LAST_ORG_ADMIN` (API-05).

**ADR** : aucun nouveau ; compléter ADR 0003 si l'implémentation de la RLS précise un point.

---

### E2 — Journal chaîné et outbox

**Objectif** : toute opération importante laisse une trace inaltérable, et tout effet asynchrone est déclenché de façon fiable et unique.
**Couvre** : R20 ; INV-6 (journal chaîné en ajout seul) ; ARCH-02, ARCH-04 à ARCH-06.

| Tâche | Contenu | Références |
|---|---|---|
| E2.1 | Table `audit_log`, trigger d'ajout seul, `AuditLog.append` (verrou consultatif, JCS, chaînage), `actor_system` pour les workers | `DATABASE_DESIGN.md` (journal) ; `SECURITY_MODEL.md` (audit) ; DB-19 |
| E2.2 | `audit.verify_chain` (tâche, commande `kimoko audit verify`, endpoint) | `API_SPECIFICATION.md` ; `CLAUDE.md` §8.2 |
| E2.3 | `outbox_event`, dispatcher Procrastinate, `LISTEN/NOTIFY`, files `default`, `outbox`, `ingest`, `publication`, `fixity` ; purge des événements dispatchés (90 j) | `ARCHITECTURE.md` (outbox, files) ; ARCH-05 ; DB-03 ; DB-21 |
| E2.4 | `processed_event` et décorateur de handler idempotent | ARCH-02, ARCH-04 |
| E2.5 | `idempotency_key` + middleware `Idempotency-Key` | `API_SPECIFICATION.md` (idempotence) |
| E2.6 | Table `notification` et service d'envoi (in-app ; e-mail via le relais SMTP) | DB-20 ; DEP-06 |
| E2.7 | Sonde de santé des workers | DEP-04 |
| E2.8 | ADR 0005 (outbox + Procrastinate) | `ARCHITECTURE.md` (ADR) |

🎬 Lancer 1 000 opérations concurrentes, exécuter `kimoko audit verify` (OK), altérer une ligne avec `app_owner` en désactivant le trigger, relancer (altération détectée au bon `seq`) ; tuer un worker pendant le traitement d'un événement et constater qu'il n'est appliqué qu'une fois.

**Critères d'acceptation**
- ⛔ 1 000 opérations concurrentes produisent une chaîne valide sans trou de `seq`.
- ⛔ Toute modification manuelle d'une entrée est détectée par `verify_chain`.
- ⛔ `UPDATE` ou `DELETE` sur `audit_log` avec `app_rw` échoue.
- ⛔ Un événement est traité exactement une fois du point de vue métier, même si le worker redémarre (`processed_event`).
- Une requête rejouée avec la même `Idempotency-Key` renvoie la même réponse ; avec un corps différent → `409 IDEMPOTENCY_KEY_REUSED` ; sans clé sur une action critique → `428 IDEMPOTENCY_KEY_REQUIRED`.

---

### E3 — Stockage, téléversement, antivirus, chiffrement

**Objectif** : stocker n'importe quel fichier autorisé, de façon chiffrée, vérifiée et reprenable en connexion faible.
**Couvre** : R4 (existence physique des fichiers) ; H-24 ; SEC-05, SEC-07 à SEC-10.

| Tâche | Contenu | Références |
|---|---|---|
| E3.1 | `ObjectStore` S3, adressage par contenu, `file_object` (avec `scan_state`), rôles de fichier | `DATABASE_DESIGN.md` §23 (E3) ; DB-06, DB-07 |
| E3.2 | `KeyProvider` (Local pour le dev, OpenBao transit), `Envelope` AES-GCM par segments ; `docs/storage-format.md` | `SECURITY_MODEL.md` (chiffrement) ; SEC-05 |
| E3.3 | Téléversement multipart présigné (`/uploads`), table `upload`, rafraîchissement des URL de parts, vérification taille + SHA-256 + type réel ; liste des types autorisés | DB-09 ; API-09 ; SEC-07, SEC-08, SEC-09 ; DEP-02 |
| E3.4 | `ingestion.scan_upload` (ClamAV, file `ingest`, réseau sans sortie) | ARCH-05 ; DEP-05 |
| E3.5 | URL de téléchargement présignées courtes, en-têtes de service (`nosniff`, `sandbox`), journal `FILE_ACCESSED` | SEC-10 |
| E3.6 | `fixity_check` (table) et vérification ciblée d'un objet | `DATABASE_DESIGN.md` §23 (E3) |
| E3.7 | ADR 0006 (adressage par contenu, enveloppe par page, effacement cryptographique, orphelins) | `ARCHITECTURE.md` (ADR) |

🎬 Envoyer un fichier de 500 Mo, couper le réseau à mi-parcours, reprendre ; envoyer EICAR (refusé) ; envoyer un SVG (refusé) ; lire l'objet brut dans MinIO (octets chiffrés).

**Critères d'acceptation**
- ⛔ Un fichier de 500 Mo est envoyé en parts reprises après coupure simulée, y compris après expiration des URL (API-09).
- Une empreinte annoncée fausse → `UPLOAD_HASH_MISMATCH`.
- ⛔ Le fichier EICAR est refusé ; aucun fichier non vérifié n'est lisible par un autre service.
- ⛔ Les objets privés sont illisibles sans DEK (lecture brute du bucket = octets chiffrés).
- SVG et HEIC refusés ; un ZIP qui dépasse les limites ou contient une traversée de chemin est refusé (SEC-07 à SEC-09).

---

### E4 — Documents, pages et blocs en construction (P1, P2)

**Objectif** : créer un document, rédiger des pages en construction avec des blocs sourcés, inviter des contributeurs.
**Couvre** : P1, P2 ; R1, R18, R19 (sources, statut, validation) ; H-01, H-07, H-08, H-09, H-21 ; DOM-01, DOM-02, DOM-04, DOM-05, DOM-08, DOM-12.

| Tâche | Contenu | Références |
|---|---|---|
| E4.1 | Tables `document`, `document_member`, `page`, `block`, `source_type` (+ données), `source`, `block_source`, `consent`, `status_change`, `validation_transition_rule` (+ données) et leurs triggers | `DATABASE_DESIGN.md` §23 (E4) ; DB-05, DB-10, DB-11, DB-12, DB-13 ; DOM-08 |
| E4.2 | Services et endpoints documents (création, liste « Mes documents », mise à jour, slug figé après la première page archivée, lien « suite » même organisation) | `API_SPECIFICATION.md` ; DOM-01, DOM-02 |
| E4.3 | Pages brouillons : ajout, mise à jour (ETag / `If-Match`), suppression, réordonnancement | H-07 ; API-01, API-03 |
| E4.4 | Blocs : texte (ProseMirror → texte brut côté serveur, limites de taille et profondeur), image, PDF, audio ; réordonnancement | SEC-11 |
| E4.5 | Sources (création, liaison, type proposé, URL jamais récupérée par le serveur), consentements avec preuve, sensibilité par bloc, statut et validation (`/blocks/{id}/trust`) | SEC-03, SEC-12 ; API-07 ; `DOMAIN_MODEL.md` (triplet de confiance) |
| E4.6 | Contributeurs invités ; visibilité interne `org` / `restricted` | H-08, H-21 ; DOM-04, DOM-05, DOM-12 ; SEC-02 |
| E4.7 | Front : « Mes documents », « Atelier », « Éditeur de page » (sans archivage), badges de confiance | `ARCHITECTURE.md` (front-end) |

🎬 P1 puis P2 : créer un document, trois pages en construction avec texte, image et source, inviter un contributeur, réordonner, montrer qu'un autre auteur de l'organisation ne voit pas les brouillons.

**Critères d'acceptation**
- ⛔ P1 et P2 du document global passent en test e2e.
- ⛔ Un brouillon n'est visible que par l'auteur et ses invités (R1) ; ni un autre auteur, ni un archiviste, ni un administrateur ne le voient (DOM-12), sauf sur un fonds institutionnel où ils sont auteurs ou invités.
- ⛔ Un invité ne peut ni archiver ni sceller.
- Deux modifications concurrentes d'une page → la seconde reçoit 412.
- Un document `restricted` n'est lisible que par auteur, invités, archivistes et administrateurs (SEC-02).
- Une validation `validated` / `rejected` sans `validated_by` est refusée par la base (DB-12).
- Un contenu ProseMirror trop gros ou trop profond est refusé (SEC-11).

---

### E5 — Archivage et scellement d'une page (P3) — **epic critique**

**Objectif** : une page archivée est figée, rendue en PDF/A, scellée par son manifeste, numérotée sans trou et stockée sous Object Lock.
**Couvre** : P3 ; R2 à R6 ; INV-1, INV-2, INV-6, INV-7 ; H-07, H-20 ; ARCH-01 ; DB-22.

| Tâche | Contenu | Références |
|---|---|---|
| E5.1 | Contrôles R5 (`prechecks.py`) | `DOMAIN_MODEL.md` (R5, archiver une page) |
| E5.2 | Rendu PDF/A (WeasyPrint, gabarit, polices libres embarquées) + validation veraPDF (image `kimoko-backend`, ADR 0029) | `ARCHITECTURE.md` (`PdfaRenderer`, `PdfaValidator`) ; `DEPLOYMENT.md` (images) |
| E5.3 | `archive:preview` + `archive_token` | `API_SPECIFICATION.md` (contrat détaillé) |
| E5.4 | `archive` transactionnel : DEK de page, copie vers `archive` + Object Lock (GOVERNANCE, 100 ans), manifeste, numéro (vérifié contre le compteur), `page_seal`, `page_key`, transition via `documents.mark_page_archived`, journal, outbox | ARCH-01 ; DB-22 ; DEP-11 ; `SECURITY_MODEL.md` (intégrité) |
| E5.5 | Triggers d'immutabilité (`trg_page_immutable`, `trg_block_immutable`, `trg_block_source_immutable`, `trg_document_state`, `trg_documented_fact_requires_source`) | `DATABASE_DESIGN.md` §23 (E5) |
| E5.6 | Archivage groupé (une transaction par page, 50 pages maximum par appel) | H-07 ; API-13 |
| E5.7 | `storage.orphan_sweep` (compte de service dédié) | `DEPLOYMENT.md` (buckets) ; ADR 0006 |
| E5.8 | `POST /pages/{id}/seal:verify` (vérification à la demande, asynchrone) | API-08 |
| E5.9 | Front : modal « Archiver la page » (aperçu, contrôles, confirmation), cadenas, empreinte, citation | `DOMAIN_MODEL.md` (citation stable) |

🎬 P3 : archiver une page, afficher son empreinte et sa citation, tenter de la modifier par l'API (409/422) et en SQL direct (erreur du trigger), tenter de supprimer l'objet dans MinIO (refusé), re-hacher le manifeste (égal à `sealed_hash`).

**Critères d'acceptation**
- ⛔ P3 passe en e2e ; INV-1, INV-2, INV-6, INV-7 sont couverts par des tests d'invariants.
- ⛔ Toute tentative de modification d'une page archivée (API **et** SQL direct) échoue.
- ⛔ Deux archivages concurrents dans le même document obtiennent des numéros consécutifs distincts.
- ⛔ Le manifeste re-haché est égal à `sealed_hash`.
- ⛔ Le PDF/A passe veraPDF.
- Un brouillon modifié après l'aperçu → `ARCHIVE_TOKEN_STALE`.
- Un objet du bucket `archive` ne peut pas être supprimé avec le compte `svc-private`.
- Un archivage groupé de 51 pages est refusé (API-13).

---

### E6 — Texte reconnu et dérivés

**Objectif** : chaque page archivée devient cherchable et consultable rapidement, sans jamais toucher à son scellé.
**Couvre** : R4 (texte reconnu) ; H-20 ; DB-14.

| Tâche | Contenu | Références |
|---|---|---|
| E6.1 | `recognize_page` : texte natif, Tesseract (hOCR → JSON de positions), faster-whisper (mots horodatés) | `ARCHITECTURE.md` (ingestion) ; DB-06 (`word_positions`) |
| E6.2 | `page_text` (un texte courant par bloc) + configuration FTS `french_unaccent` + index | DB-14 ; `DATABASE_DESIGN.md` (FTS) |
| E6.3 | Dérivés : miniatures, versions légères, audio Opus (bucket `derivatives`) | `DOMAIN_MODEL.md` (représentations) |
| E6.4 | `rerun_ocr` (nouveau moteur sans toucher au scellé), événement `PageTextUpdated` | ARCH-06 |
| E6.5 | Lecture du texte reconnu et des dérivés d'une page archivée : `GET /pages/{id}/text` et liens de téléchargement des dérivés | API-08 ; ADR 0046 |

🎬 Archiver un scan en français et un audio de 2 min ; montrer le texte reconnu, surligner un mot dans la visionneuse, écouter l'audio à partir d'un mot.

**Critères d'acceptation**
- Un scan de test en français est retrouvé par un mot qu'il contient.
- Les positions permettent de surligner le mot dans la visionneuse.
- Un audio de 2 min est transcrit avec horodatage par mot.
- ⛔ Relancer l'OCR ne modifie ni `sealed_hash` ni les objets du bucket `archive`.

---

### E7 — Import d'un fichier (P4)

**Objectif** : transformer un fichier existant en pages archivées, après revue page par page.
**Couvre** : P4 ; R10 à R13 ; DOM-10 ; API-10, API-15.

| Tâche | Contenu | Références |
|---|---|---|
| E7.1 | `imported_file`, `import_page_preview`, machine à états de l'import (état `accepting`, un import actif par document ; le dépôt naît en E7.3) | `DATABASE_DESIGN.md` §11 ; `DOMAIN_MODEL.md` §6.3 ; ADR 0047 |
| E7.2 | Conversions (LibreOffice, images, ZIP d'images), découpe par page, versions d'outils enregistrées (`conversion_engine`). Découpée en E7.2a (image `worker-ingest` avec LibreOffice, mesures), E7.2c (faite : garde contre les macros, `ingestion.convert_import`, évènements, côté `archiving`, ADR 0049), E7.2b (règles pures et fournisseurs ; faite : `conversion.py`, `LibreOfficeConverter`, `PypdfSplitter`, `ImageImport`, H-38), E7.2c (tâche `ingestion.convert_import`, événements, journal) ; ni OCRmyPDF ni Ghostscript | SEC-09 ; `DEPLOYMENT.md` (image `backend-ingest`) ; ADR 0048 |
| E7.3 | (E7.3a : création et lecture ; E7.3b : revue et rejet, faite, ADR 0050 ; E7.3c : acceptation asynchrone, faite, ADR 0051) Revue page par page avec saisie des métadonnées ; valeurs par défaut des contrôles R5 ; acceptation asynchrone → pages archivées dans l'ordre ; ajout à un document importé non scellé | DOM-10 ; API-10 ; API-15 ; R12, R13 |
| E7.4 | Front : écran d'import (envoi, progression, revue, acceptation) | — |

🎬 P4 : importer un `.docx` de 5 pages, revoir chaque page, accepter, constater 5 pages archivées avec deux empreintes chacune (original et représentation).

**Critères d'acceptation**
- ⛔ P4 passe en e2e.
- Un `.docx` de 5 pages donne 5 pages archivées en PDF/A valides.
- L'original et la représentation ont chacun leur empreinte ; `conversion_engine` est renseigné.
- Un fichier corrompu donne un état `failed` lisible par l'auteur.
- L'acceptation d'un import de plusieurs centaines de pages répond `202` et se suit par polling (API-15).

---

### E8 — Scellement du document, erratum, chronologie (P6, P7)

**Objectif** : fermer un document définitivement, corriger une erreur par une page d'erratum, lire un document dans le temps.
**Couvre** : P6, P7 ; R3, R7, R8, R9 ; INV-10 ; H-10 ; DOM-03, DOM-06, DOM-09 ; DB-23.

| Tâche | Contenu | Références |
|---|---|---|
| E8.1 | (faite, ADR 0052) `DocumentSealService` + trigger `trg_a_document_sealed` ; refus sans page archivée ; confirmation qui annonce qu'aucun erratum ne sera plus possible | DOM-06, DOM-09 ; DB-23 |
| E8.2 | (faite) Erratum (`corrects_page_id`, même document, renvoi calculé, vue `v_page_errata`) : `POST /pages/{id}/errata`, `corrects_page` et `errata` au détail d'une page | DOM-03 ; R3 |
| E8.3 | (faite) Vue chronologique `GET /documents/{id}/timeline` : pages archivées datées par date de début puis numéro, puis non datées ; `from`/`to` par chevauchement | `API_SPECIFICATION.md` |
| E8.4 | (faite, ADR 0053) Lien « suite » entre documents : refus de cycle (service + trigger, verrou consultatif), lecture inverse `followed_by`, prédécesseur `continues` au détail | H-10 ; DOM-02 |

🎬 P6 et P7 : corriger une page par un erratum, afficher le renvoi ; sceller le document, constater la disparition du bouton « Ajouter une page » et le refus de l'API.

**Critères d'acceptation**
- ⛔ P6 et P7 passent en e2e ; INV-10 est couvert par un test d'invariant.
- Sceller avec un brouillon restant → `DRAFT_PAGES_REMAIN`.
- Sceller un document sans page archivée est refusé (DOM-06).
- ⛔ Après scellement, aucune page (ni erratum) ne peut être ajoutée, par l'API comme en SQL direct (DOM-09).
- Un document scellé ne change plus, sauf sa visibilité interne (DB-23).

---

### E9 — Recherche privée (P10)

**Objectif** : retrouver la bonne page par un mot, sans jamais voir ce qu'on n'a pas le droit de voir.
**Couvre** : P10 ; R21 ; INV-4 (droits avant la recherche) ; H-21 ; DEP-10.

| Tâche | Contenu | Références |
|---|---|---|
| E9.1 | `PostgresFtsBackend` derrière l'interface `SearchBackend`, filtre de droits **dans la requête** | `ARCHITECTURE.md` (recherche) ; DB-02 |
| E9.2 | Endpoint `/search` : extraits, positions, citation ; aucune chaîne de requête dans les journaux d'accès | `API_SPECIFICATION.md` ; DEP-10 |
| E9.3 | Front : écran Recherche + ouverture de la visionneuse au bon passage | — |
| E9.4 🔷 ROAD-04 | Jeu d'évaluation de 50 requêtes sur le corpus de test (`tests/fixtures/search_eval/`) et script de score | `dossier-technique.md` §12.3 |

🎬 P10 : chercher un mot, ouvrir le résultat au bon passage surligné ; montrer qu'un brouillon d'un autre auteur et un document d'une autre organisation n'apparaissent pas.

**Critères d'acceptation**
- ⛔ P10 passe en e2e.
- Sur le jeu d'évaluation, la bonne page est dans les 5 premiers résultats pour **≥ 90 %** des requêtes.
- ⛔ Aucun résultat d'une autre organisation ni du brouillon d'un autre auteur (tests canaris).
- Les termes de recherche n'apparaissent dans aucun journal (DEP-10, SEC-06).

---

### E10 — Module Publication : demandes, autorisation, contrôles (P5)

**Objectif** : l'auteur autorise une publication, la plateforme contrôle automatiquement avant toute mise en ligne.
**Couvre** : P5 ; R14, R15 ; INV-3, INV-11, INV-12 ; H-03, H-11 ; DOM-07 ; DB-16, DB-17, DB-27 ; API-12, API-14.

| Tâche | Contenu | Références |
|---|---|---|
| E10.1 | (faite, ADR 0057) Tables `publication_request`, `publication_scope_item`, `publication_authorization`, `publication_policy` (+ règles globales), `publication_check_run`, `publication_check_result`, vue `v_publication_run_ready` ; machine à états ; déclaration de responsabilité versionnée | `DATABASE_DESIGN.md` §23 (E10) ; DB-16 ; DOM-07 |
| E10.2 | Résolution du périmètre (document, pages, blocs, exclusions, pages futures) ; blocs `sacred` / `restricted` exclus d'office | API-14 ; INV-12 ; H-03 |
| E10.3 | Cadre `PublicationCheck` + règles de phase 1 ; règle `consent.living_person_sheet` **inactive** jusqu'à la phase 2 ; règles d'avertissement non disponibles → `skipped` | `dossier-technique.md` §8.8 ; DB-27 ; DB-17 |
| E10.4 | Override humain d'un `uncertain` (jamais d'un `failed` bloquant) ; paramétrage d'une règle globale par l'organisation sans pouvoir la désactiver | API-12 ; INV-11 |
| E10.5 | Front : écran Publication (périmètre, contrôles, corrections, déclaration) | — |

🎬 P5 : autoriser la publication d'un document avec un bloc sans consentement ; montrer le contrôle bloquant, corriger, relancer, obtenir des contrôles tous `passed`.

**Critères d'acceptation**
- ⛔ P5 passe en e2e.
- ⛔ INV-3 : un périmètre contenant une page non archivée est refusé.
- ⛔ INV-11 : seul `passed` compte ; un contrôle bloquant `failed`, `error` ou `skipped` bloque la publication, un `uncertain` aussi tant qu'aucune personne habilitée ne l'a levé (E10.4).
- ⛔ INV-12 : un bloc `sacred` n'entre jamais dans un périmètre.
- Chaque résultat conserve règle, version, gravité et preuve ; `details` ne contient aucun extrait de contenu (DB-17).
- Une demande en `needs_correction` peut être abandonnée (DOM-07).

---

### E11 — Base publique, publisher, API publique, portail (P8, P9)

**Objectif** : publier une copie nettoyée dans une zone publique physiquement séparée, consultable par tous sur le portail.
**Couvre** : P8, P9 ; R15, R16, R18 ; INV-8, INV-9 ; H-03, H-18, H-23 ; DB-18, DB-26 ; DEP-09, DEP-12 ; API-17.

| Tâche | Contenu | Références |
|---|---|---|
| E11.1 | Migrations `kimoko_public` (schéma `pub`, dont `pub.oai_record`) ; rôles `publisher_writer` / `public_reader` | `DATABASE_DESIGN.md` (base publique) ; DB-26 |
| E11.2a | Tables privées `publication`, `publication_page`, `public_representation`, `publication_history` | `DATABASE_DESIGN.md` §12, §23 (E11) ; DB-18 ; ADR 0067 |
| E11.2b | Domaine pur de la copie publique : blocs publiés, « Non sourcé », texte public et positions de mots filtrés, identifiant public et citation | R16, R18 ; INV-8, INV-12 ; H-18 |
| E11.2c1 | Fichiers de la copie publique : page entière nettoyée, miniature de la page, miniature et version légère des blocs image, contrôles rejoués sur la copie | R16 ; ADR 0043, 0062, 0063, 0067, 0069 |
| E11.2c2 | Rendu partiel « Extrait — blocs publiés », fichiers du texte public et des positions de mots, PDF des blocs nettoyés et servis à part | R16 ; ADR 0043, 0062, 0063, 0067, 0069, 0070 |
| E11.3a | Migration `public_representation.block_id` ; briques d'écriture publique du publisher (upsert idempotent dans `pub.*`, bucket `public` adressé par contenu, purge du cache interne) ; service `worker-publisher` contrôlé au démarrage | ADR 0003, 0070, 0071 ; DEP-09 ; DEP-12 |
| E11.3b1 | Événement `PublicationReady` aux deux passages à `ready` ; chargement des handlers du publisher (`worker.EXTRA_HANDLERS`) ; `PublicZone` passée aux tâches (`JobResources.public_zone`) ; façades de lecture pour la copie (document et pages, organisation, rendu HTML du texte, réglages du stockage privé) | ADR 0071, 0072 ; INV-11 |
| E11.3b2 | Assemblage pur du contenu public (`PublicationContent`, lignes `public_representation`) ; écritures privées `publication`, `publication_page`, `public_representation`, `publication_history` | ADR 0071, 0072 ; R16 ; INV-8, INV-9 ; H-18 |
| E11.3b3 | Service de publication et handler `publication.generate_public_copy` (file `publication`) : copie publique, écriture bucket puis `pub` puis zone privée, journal, historique, purge, rejeu sans doublon ; tests canari, « Non sourcé », idempotence, rendu WeasyPrint réel | ADR 0003, 0071, 0072 ; R16 ; INV-3, INV-8 ; H-23 |
| E11.3c | Commande `publisher rebuild --org <slug>` : reconstruction de la zone publique depuis la zone privée | ADR 0003, 0071 ; DEP-09 |
| E11.4a | Service `public-api`, socle et catalogue : sessions en lecture seule, curseurs signés, erreurs `problem+json`, limitation de débit en mémoire par adresse (`429`, `Retry-After`), CORS `GET`, cache (`s-maxage=300`, `ETag`, `Surrogate-Key`), `/ready` sonde le bucket `public` ; `/organizations`, `/organizations/{org_slug}`, `/publications` (filtres, tris) et `/publications/{org_slug}/{slug}` ; contrat d'import vérifié (n'importe rien de `modules/`) ; aucune variable de connexion à la base privée | `API_SPECIFICATION.md` §10.1, §10.4 ; API-17 ; ADR 0074 |
| E11.4b | Pages publiques : liste (ordre numéro ou chronologie), page (§10.2), fichiers et médias de bloc (`302`), positions des mots, citation (`/cite`) | `API_SPECIFICATION.md` §10.1, §10.2 ; API-17 ; INV-8 ; ADR 0075 |
| E11.4c | Recherche publique `/search` sur `pub.search_entry` (P9) : publications actives et non expirées seulement, page trouvée par son texte (titre en bonus), extrait `<mark>`, `total_estimate` plafonné à 1 000, pas de `highlights` ; débit 60/min/IP ; test canari | `API_SPECIFICATION.md` §10.1 ; INV-9 ; P9 ; ADR 0076 |
| E11.5 | OAI-PMH `oai_dc` (`GET` et `POST`, six verbes, sets par organisation, `resumptionToken` signé), suppressions exposées (publication retirée, suspendue ou expirée servie comme supprimée), Dublin Core complété par le publisher, débit 30/min/IP | `API_SPECIFICATION.md` §11 ; DB-26 ; API-17 ; ADR 0077 |
| E11.6a | Portail Next.js, socle : accueil (publications récentes, organisations), page d'une organisation (tris), page introuvable et pannes, rendu serveur sans cache, conteneur `portal` | `ARCHITECTURE.md` §16.3 ; INV-3 ; ADR 0003, 0078 |
| E11.6b | Portail : publication (ordre / chronologie), page, citer | `ARCHITECTURE.md` §16.3, §16.4 ; H-18 ; INV-8 |
| E11.6c1 | Portail : recherche multi-organisations, filtres, résultats | P9 ; INV-9 ; ADR 0076 |
| E11.6c2 | Portail : surlignage de la page ouverte depuis un résultat | P9 ; INV-9 ; ADR 0076 |
| E11.6d | Portail : tests de bout en bout P8 et P9, canari (« Signaler » : E12.2) | P8, P9 ; INV-3, INV-9 |
| E11.7 | Pages futures d'une publication « document entier » | H-03 |
| E11.8 🔷 ROAD-05 | Organisation canari (seed `dev` et `staging`) et test canari anti-fuite exécuté en CI | SEC-19 ; `dossier-technique.md` §12.4 |

🎬 P8 et P9 : publier un document avec un bloc exclu ; consulter la publication sur le portail, citer une page, constater que le bloc exclu n'apparaît nulle part ; lancer `public-api` avec seulement les variables de la zone publique.

**Critères d'acceptation**
- ⛔ P8 et P9 passent en e2e.
- ⛔ Un bloc exclu n'apparaît ni dans la page publique, ni dans le texte public, ni dans la recherche publique, ni dans les métadonnées du PDF public (test canari).
- Une page publiée affiche la même citation stable que dans l'espace privé (H-18).
- « Non sourcé » est affiché pour un bloc sans source.
- Le validateur OAI-PMH passe.
- ⛔ L'API publique démarre et fonctionne **sans** variable de connexion à la base privée.
- Le bucket `public` n'a aucune politique anonyme (DEP-12).

---

### E12 — Retrait, expiration, suspension, signalements, retrait de page (H-02)

**Objectif** : retirer vite ce qui doit l'être, sans jamais altérer l'archive, et traiter les signalements du public.
**Couvre** : R17 ; H-02, H-12, H-23 ; ARCH-07 ; API-17, API-18 ; DOM-11, DOM-14 ; DB-15 ; SEC-16.

| Tâche | Contenu | Références |
|---|---|---|
| E12.1 | Retrait, expiration (tâche quotidienne), suspension, reprise (journalisée) ; purge index, objets, cache ; OAI `deleted` ; publication retirée → 404 public | DOM-11 ; API-17 ; H-23 |
| E12.2 | Signalements publics : `pub.incoming_report` en ajout seul, relève par le publisher vers `publication_report`, jeton anti-robot, contact effacé après traitement ; ADR 0007 | ARCH-07 ; API-18 ; SEC-16 ; H-12 |
| E12.3 | Révocation de consentement → retrait automatique (`ConsentRevoked`) | ARCH-06 |
| E12.4 | Retrait exceptionnel de page : `page_withdrawal`, double validation, quarantaine, effacement cryptographique (motif légal ou données personnelles seulement), mention publique au numéro de la page | H-02 ; DOM-14 ; DB-15 ; `SECURITY_MODEL.md` (crypto-shredding) |
| E12.5a | Front : gérer une publication, consultation et accès : section « Sur le portail » en tête de l'écran Publication (état, titre public, dates, pages publiées, licence, téléchargement, fin, motif, « Voir sur le portail »), lien « Voir la publication » sur l'écran du document, écran adapté aux non-auteurs ; aucune action | R17 ; H-21 ; INV-4, INV-9 ; ADR 0085 |
| E12.5b | Front : retirer une publication (dialogue, motif, confirmation) | R17 ; H-23 ; ADR 0083 |
| E12.5c | Front : suspendre et reprendre une publication (administrateur) | H-12 ; DOM-11 ; ADR 0084 |
| E12.5d | Front : modifier les options (fin, téléchargement, pages archivées plus tard ; cette dernière masquée pour une sélection) | H-03 ; ADR 0085 |

🎬 Retirer une publication et constater sa disparition immédiate du portail, de la recherche et du bucket public ; envoyer un signalement depuis le portail et le traiter ; retirer une page archivée avec double validation et montrer la mention publique.

**Critères d'acceptation**
- ⛔ Après retrait, la page n'est plus accessible (404 sur l'API publique, absente de la recherche, objet absent du bucket public) et la page archivée est intacte (`sealed_hash` inchangé).
- ⛔ Après effacement cryptographique, l'objet `archive` existe mais n'est plus déchiffrable, et la mention de retrait est visible au numéro de la page.
- Une approbation de retrait par la même personne que la demande → `WITHDRAWAL_APPROVAL_INVALID` (DOM-14).
- E12.5 : « Voir la publication » est proposé à toute personne qui lit le document ; les actions affichées suivent seulement `can` ; le motif d'un retrait ou d'une suspension n'apparaît qu'aux personnes qui ont `publication.authorize` sur le document (l'auteur lit le motif d'une suspension ; un archiviste hors fonds institutionnel ne relit pas le motif de son retrait) ; aucune action hors connexion (RCT-E12-11 pour la consultation).
- Un effacement cryptographique pour un motif autre que légal ou données personnelles est refusé (DB-15).
- `public-api` n'écrit que dans `pub.incoming_report` (test de privilèges).

---

### E13 — Administration, intégrité, sauvegardes (P12)

**Objectif** : administrer, prouver l'intégrité dans le temps, restaurer après sinistre et sortir les données sans dépendre de la plateforme.
**Couvre** : P12 ; R20 ; INV-5 (supervision sans contenu), INV-6 ; DEP-17, DEP-18 ; SEC-15, SEC-18 ; API-06, API-11 ; DOM-13.

| Tâche | Contenu | Références |
|---|---|---|
| E13.1 | Écrans d'administration : membres, rôles, désactivation de compte avec pseudonymisation, journal (filtres), vérification de chaîne | SEC-15 ; DOM-13 |
| E13.2 | `fixity_sweep` sur toutes les copies + rapports + alertes (`FixityFailed`) | `DEPLOYMENT.md` (tâches planifiées, alertes) ; ARCH-06 |
| E13.3 | Réplication MinIO, pgBackRest, restic ; runbooks de restauration **testés** ; procédure d'accès exceptionnel à la base de production | `DEPLOYMENT.md` (sauvegardes, runbooks) ; DEP-17, DEP-18 ; SEC-18 |
| E13.4 | Export autonome d'un document (BagIt + Dublin Core + PREMIS + manifestes), ressource `/exports/{id}`, script `verify_export.py` sans dépendance au code de la plateforme | API-06 |
| E13.5 | Registre des traitements ; supervision centrale (anomalies sans contenu, fonctions `SECURITY DEFINER`) ; routes `/platform/*` de modération | DB-04, DB-25 ; API-11 |
| E13.6 | ADR 0008 (observabilité et filtrage des journaux) si non écrit en E0 | ARCH-03 |

🎬 P12 : vérifier la chaîne du journal depuis l'écran d'administration ; altérer un objet de la réplique et voir l'alerte ; restaurer la plateforme complète sur une machine vierge ; vérifier un export hors plateforme.

**Critères d'acceptation**
- ⛔ P12 passe en e2e.
- ⛔ Une altération volontaire d'un objet de la réplique est détectée en moins de 30 jours (test accéléré : immédiatement par vérification ciblée).
- ⛔ Une restauration complète depuis sauvegarde sur une machine vierge est réalisée, chronométrée et documentée, dans les objectifs RPO ≤ 5 min et RTO ≤ 8 h (DEP-18).
- ⛔ L'export d'un document scellé se vérifie hors plateforme avec `verify_export.py`.
- Un compte désactivé n'apparaît plus sous son nom ; son identifiant reste dans le journal (SEC-15).

---

### E14 — PWA hors connexion (P11)

**Objectif** : collecter sur le terrain sans réseau (photos, audio, texte) et synchroniser sans perte ni doublon.
**Couvre** : P11 ; H-24 ; API-16 ; DOM-15 ; SEC-17.

| Tâche | Contenu | Références |
|---|---|---|
| E14.1 | Service worker (Workbox), cache de l'application, installation | `ARCHITECTURE.md` (PWA) |
| E14.2a | Base locale (Dexie) : collectes rangées par personne et organisation, file d'opérations, purge à la déconnexion après avertissement s'il reste des collectes non envoyées, éléments synchronisés gardés 7 jours au plus | SEC-17 |
| E14.2b | Écran de collecte : liste, nouveau document, pages et texte, ouvert sans réseau pour la dernière personne connectée ; nouveaux documents seulement | SEC-17 ; P11 |
| E14.2c | Photos et sons par les applications du téléphone, légende, appareil plein | SEC-17 ; H-24 |
| E14.3 | `/sync/drafts` (dont `create_document`), gestion des conflits (copie de brouillon), reprise des téléversements ; refus des actions irréversibles reçues hors connexion | API-16 ; DOM-15 ; API-09 |
| E14.4 | Mode « connexion faible » : aperçus réduits d'abord, original toujours envoyé | H-24 |

🎬 P11 : passer le navigateur hors ligne, créer un document et trois pages (photo, texte, audio), revenir en ligne, couper au milieu de la synchronisation, reprendre.

**Critères d'acceptation**
- ⛔ P11 passe en e2e (Playwright) : tout est synchronisé sans doublon, y compris après une coupure au milieu de la synchronisation.
- Une demande d'archivage préparée hors connexion est refusée à la synchronisation avec `OFFLINE_IRREVERSIBLE_FORBIDDEN` (DOM-15) et l'auteur est invité à archiver en ligne.
- Les données locales sont purgées à la déconnexion ; les éléments synchronisés ne restent pas plus de 7 jours sur l'appareil (SEC-17).

---

### E15 — Durcissement et recette pilote

**Objectif** : rendre la plateforme sûre, accessible, mesurable et prête pour des données réelles.
**Couvre** : tous les invariants ; SEC-04, SEC-19 ; DEP-01, DEP-03, DEP-13, DEP-15, DEP-16.

| Tâche | Contenu | Références |
|---|---|---|
| E15.1 | Tests de charge (Locust ou k6) au dimensionnement pilote ×3 (30 000 pages, 150 utilisateurs) ; révision de l'estimation de volume et de l'absence de PgBouncer | DEP-01, DEP-13 |
| E15.2 | Revue de sécurité OWASP ASVS niveau 2, tests d'intrusion basiques, en-têtes, ZAP ; TLS interne en production | `SECURITY_MODEL.md` (conformité) ; SEC-04 |
| E15.3 | Accessibilité (axe-core en CI, revue manuelle) ; poids des pages du portail | — |
| E15.4 | Tableaux de bord Grafana : pages archivées, utilisateurs actifs (critère de passage), erreurs, files de tâches, intégrité | `DEPLOYMENT.md` (supervision) |
| E15.5 | Documentation utilisateur (FR) des 7 écrans prioritaires | — |
| E15.6 🔷 ROAD-06 | Chaîne de mise en production : registre d'images dans le pays, signature cosign, SBOM, OpenBao scellé (Shamir 2 sur 3), MFA Keycloak, organisation canari et sonde quotidienne en production, rôle `app_owner` sans connexion hors migrations, premier déploiement `prod` | DB-01 ; DEP-03, DEP-15, DEP-16 ; SEC-05, SEC-19 ; DEP-14 |

🎬 Rapport de charge, rapport ASVS, rapport d'accessibilité, tableau de bord du pilote alimenté, déploiement `prod` à partir d'images signées.

**Critères d'acceptation** : ceux de la sortie de phase 1 (§5).

---

## 5. Sortie de la phase 1 et mise en production du pilote

### 5.1 Critères de sortie (tous ⛔)

1. Les parcours **P1 à P12** passent en e2e sur `staging`.
2. Tous les tests d'invariants (`make test-invariants`) et tous les tests canaris passent.
3. Aucune vulnérabilité de gravité haute ou critique ouverte (revue ASVS, ZAP, dépendances).
4. Restauration complète testée et documentée dans les objectifs DEP-18.
5. Les critères de réussite du pilote sont **mesurables** dans Grafana (§5.2).
6. OpenBao en place, `LocalKeyProvider` désactivé (SEC-05) ; MFA active pour les rôles sensibles (SEC-01, DEP-14).
7. Documentation utilisateur des 7 écrans prioritaires livrée.
8. Gael valide la mise en production.

### 5.2 Critères de réussite du pilote (document global §2.10)

Mesurés pendant six mois après la mise en production :

| Critère | Mesure | Source |
|---|---|---|
| Au moins 500 pages archivées | Compteur de pages `archived` | Tableau de bord E15.4 |
| Au moins 30 utilisateurs actifs | Utilisateurs ayant effectué au moins une action d'écriture ou de consultation authentifiée dans les 30 derniers jours 🔷 ROAD-07 | Tableau de bord E15.4 |
| La recherche retrouve la bonne page dans la grande majorité des cas | Score du jeu d'évaluation (≥ 90 % en top 5), réévalué sur un échantillon du fonds réel | E9.4 |
| Aucune page archivée altérée | `fixity_sweep` sans échec non expliqué ; `verify_chain` OK | E13.2 |
| Une partie du fonds publiée et consultée | Publications actives, consultations du portail | Tableau de bord E15.4 |
| Des retours qui confirment l'intérêt de la phase 2 | Retours qualitatifs des utilisateurs | Hors plateforme |

---

## 6. Phase 2 — Recherche relationnelle, patrimoine de connaissances, immersion individuelle

**Critère d'entrée** : 500 pages archivées et 30 utilisateurs actifs (doc global), **et** décision explicite de Gael. Claude Code ne commence aucune tâche de phase 2 sans cette instruction.

### 6.1 Préparation de la phase (avant E20) 🔷 ROAD-08

| Tâche | Contenu |
|---|---|
| E2x.0a | Reprendre dans `DATABASE_DESIGN.md` les définitions des tables réservées (§19) à partir du dossier technique §6.9–6.10 |
| E2x.0b | Reprendre dans `API_SPECIFICATION.md` les contrats des endpoints réservés (§14) |
| E2x.0c | Trancher les questions ouvertes du document global qui touchent la phase (accès des visiteurs à l'immersion, livrables en documents, liste finale des niveaux de validation) ; ADR |
| E2x.0d | Détailler les tâches et critères des epics E20 à E26 dans ce fichier (même format que la phase 1) |

### 6.2 Epics

| Epic | Contenu | Dépend de | Critères d'acceptation principaux |
|---|---|---|---|
| **E20 — Passages et recherche par le sens** | `passage`, `passage_embedding` (pgvector), `HybridBackend` (RRF), reprise du corpus existant, `/search?mode=semantic|hybrid` | Phase 1 | La recherche hybride améliore le score du jeu d'évaluation ; les passages ne viennent que de pages archivées (trigger) |
| **E21 — Couche IA** | `AiGateway`, fournisseurs (Ollama/vLLM, distant optionnel), prompts versionnés, sortie structurée, « Non sourcé » automatique, `ai_trace`, quotas | E20 | Une référence inventée par le modèle (test avec faux fournisseur) est supprimée et signalée ; aucun passage non autorisé n'est envoyé (test canari sur la charge utile) |
| **E22 — Patrimoine de connaissances** | Extraction d'entités, fiches, relations entre entités, file de validation, fiches de personnes vivantes privées, visibilité stricte, fiches publiques via le publisher ; **activation de la règle `consent.living_person_sheet`** | E20, E21 | Une fiche ne révèle ni compteur global ni lien fondé sur un document privé (test) ; DB-27 levé |
| **E23 — Relations entre passages** | 12 types de relations, justification obligatoire, validation humaine, graphe (`/graph`) | E20, E22 | Une relation proposée par l'IA reste `proposed` tant qu'une personne ne l'a pas validée |
| **E24 — Validation graduée et contestation** | Pairs indépendants, comité, contestation sourcée, annotation de source (H-22), horodatage RFC 3161 (H-17) | E22, E23 | Un validateur ne peut pas valider sa propre contribution ; une annotation n'altère jamais la page scellée (et répond au cas DOM-09) |
| **E25 — Immersion individuelle** | Explorer, rapprocher, confronter, dialoguer (SSE), livrables → documents (H-13), pause et reprise ; mode visiteur sur le public (H-05) | E21, E23 | L'immersion d'un visiteur n'accède qu'à l'index public ; « l'autre aspect » ne fabrique pas d'opposition |
| **E26 — Laboratoire d'idées manuel** | `research_idea` et son cycle, privé par défaut | E22 | Les états `on_hold`, `abandoned`, `refuted` sont conservés |

### 6.3 Sortie de phase 2

À fixer en E2x.0d. Au minimum : tous les tests de phase 1 restent verts ; aucun envoi de contenu non autorisé à un fournisseur d'IA (canari) ; toute affirmation produite par l'IA est sourcée ou marquée « Non sourcé ».

---

## 7. Phases 3 et 4

Même règle d'entrée : décision explicite de Gael, puis préparation (définitions des tables et endpoints réservés, questions ouvertes, détail des tâches).

### 7.1 Phase 3 — Transmission, veille, immersion collaborative, laboratoire d'idées

| Epic | Contenu |
|---|---|
| E30 — Transmission | Parcours d'apprentissage, questions, exercices sourcés |
| E31 — Immersion collaborative | Rôles, votes de priorisation, synthèse des convergences et divergences |
| E32 — Laboratoire d'idées assisté par IA | Propositions d'hypothèses et d'expériences, toujours sourcées |
| E33 — Veille | Requêtes surveillées, alertes internes, portail |
| E34 — Connecteurs externes | Sources externes avec licence obligatoire (H-04) |
| E35 — Identifiants pérennes | ARK/DOI, ORCID, exports RIS/BibTeX enrichis (H-18) |
| E36 — OpenSearch | Seulement si les volumes l'exigent (mesures à l'appui, ADR) |

### 7.2 Phase 4 — Découverte de l'inconnu et décision

| Epic | Contenu |
|---|---|
| E40 — Découverte de l'inconnu | Analyses du graphe, 3 à 5 pistes classées et notées |
| E41 — Moteur de décision | Scénarios sourcés, trous documentaires visibles ; le système compare sans recommander |
| E42 — Passage à l'échelle | Instances séparées, partitionnement, éventuellement Kafka et Kubernetes (par ADR, `ARCHITECTURE.md` et `DEPLOYMENT.md`) |

---

## 8. Couverture des invariants par epic

Un invariant est testé dans l'epic qui le crée. Les epics suivants ne doivent jamais faire régresser ces tests.

| Invariant | Créé et testé en | Renforcé en |
|---|---|---|
| INV-1 (page archivée immuable, erratum) | E5 | E8 (erratum), E12 (seule sortie `withdrawn`) |
| INV-2 (numéro définitif, ajout à la fin) | E5 | E7 (import), E8 (erratum) |
| INV-3 (rien de public par défaut, seul l'archivé est publiable) | E10 | E11 |
| INV-4 (droits appliqués avant recherche, affichage, comptage, traitement) | E1 | E9 (recherche), E11 (copie publique) |
| INV-5 (isolation entre organisations, pas d'accès central implicite) | E1 | E13 (supervision sans contenu) |
| INV-6 (journal en ajout seul, chaîné) | E2 | E13 (vérification depuis l'administration) |
| INV-7 (l'IA ne valide jamais ; pas de fait documenté sans source) | E4 (`validated_by`, DB-12), E5 (`trg_documented_fact_requires_source`) | E21 (couche IA) |
| INV-8 (« Non sourcé » sur un bloc publié sans source) | E11 | E21 (« Non sourcé » automatique) |
| INV-9 (aucun extrait privé pour un visiteur) | E11 (canaris) | E12, E15 (sonde), E22 et E25 |
| INV-10 (document scellé fermé) | E8 | — |
| INV-11 (seul `passed` compte) | E10 | E11 (pages futures) |
| INV-12 (savoir `sacred` jamais publié) | E4 (sensibilité), E10 (exclusion d'office) | E11 (générateur) |

L'intitulé exact de chaque invariant est celui de `CLAUDE.md` §3.

---

## 9. Répartition des précisions du pack par epic

Ce tableau garantit qu'aucune précision n'est oubliée. Une précision est implémentée dans l'epic indiqué et vérifiée par un test quand c'est possible.

| Epic | Précisions |
|---|---|
| E0 | ARCH-03 ; DB-24, DB-25 ; SEC-06, SEC-13, SEC-14 ; DEP-05, DEP-07, DEP-08, DEP-11 (configuration du bucket), DEP-19, DEP-20 |
| E1 | DB-02, DB-04, DB-08 ; API-02, API-04, API-05 ; SEC-01 ; DEP-14 (dev) |
| E2 | ARCH-02, ARCH-04, ARCH-05, ARCH-06 ; DB-03, DB-19, DB-20, DB-21 ; DEP-04, DEP-06 |
| E3 | DB-06, DB-07, DB-09 ; API-09 ; SEC-05, SEC-07, SEC-08, SEC-09, SEC-10 ; DEP-02 |
| E4 | DOM-01, DOM-02, DOM-04, DOM-05, DOM-08, DOM-12 ; DB-05, DB-10, DB-11, DB-12, DB-13 ; API-01, API-03, API-07 ; SEC-02, SEC-03, SEC-11, SEC-12 |
| E5 | ARCH-01 ; DB-22 ; API-08, API-13 ; DEP-11 (rétention par objet) |
| E6 | DB-14 |
| E7 | DOM-10 ; API-10, API-15 |
| E8 | DOM-03, DOM-06, DOM-09 ; DB-23 |
| E9 | DEP-10 |
| E10 | DOM-07 ; DB-16, DB-17, DB-27 ; API-12, API-14 |
| E11 | DB-18, DB-26 ; API-17 ; DEP-09, DEP-12 ; SEC-19 (canari en CI) |
| E12 | ARCH-07 ; DOM-11, DOM-14 ; DB-15 ; API-18 ; SEC-16 |
| E13 | DOM-13 ; API-06, API-11 ; SEC-15, SEC-18 ; DEP-17, DEP-18 |
| E14 | DOM-15 ; API-16 ; SEC-17 |
| E15 | DB-01 ; SEC-04, SEC-19 (sonde en production) ; DEP-01, DEP-03, DEP-13, DEP-15, DEP-16 ; DEP-14 (production) |

---

## 10. Risques du plan et parades

| Risque | Effet | Parade |
|---|---|---|
| PDF/A et veraPDF plus difficiles que prévu (polices, scripts non latins, images) | E5 retardé, tout le plan glisse | Commencer E5.2 par un prototype sur le corpus de test ; gabarit minimal d'abord ; ne pas enrichir la mise en page avant la fin de E5 |
| Qualité OCR et transcription faible sur le fonds réel (langues locales, manuscrits) | Recherche peu utile, critère du pilote compromis | Mesurer tôt sur un échantillon réel (E6) ; moteurs remplaçables (`rerun_ocr`) ; saisie manuelle du texte possible |
| Connexion faible plus contraignante que prévu sur le terrain | Collecte abandonnée | E14 testé sur réseau dégradé simulé ; H-24 ; envoi différé |
| Règles de publication trop strictes | Peu de publications, critère « fonds publié » compromis | Messages de correction clairs (E10.5) ; revue des règles avec Gael après les premières publications |
| Exploitation sous-estimée (sauvegardes, clés OpenBao, mises à jour) | Perte de données ou indisponibilité | E13 avant toute donnée réelle ; runbooks testés ; restauration mensuelle sur `staging` |
| Pays et partenaire du pilote non fixés (question ouverte du document global) | Hébergement, langues et registre d'images incertains | Concevoir pour un hébergement dans le pays (DEP-16) ; i18n prête (H-16) ; décision attendue avant E15.6 |
| Dérive de périmètre vers la phase 2 pendant la phase 1 | Noyau inachevé | Tables et endpoints réservés interdits ; toute demande de phase 2 passe par Gael |

---

## 11. Précisions ajoutées par ce fichier

| Id | Précision | Raison |
|---|---|---|
| ROAD-01 | Jalons J0 à J5 regroupant les epics de la phase 1 | Points de démonstration intermédiaires pour Gael et le partenaire du pilote |
| ROAD-02 | Parallélisme permis seulement aux points de §3.2, une seule chaîne de migrations par base | Accélérer sans conflits de migration |
| ROAD-03 | Tâche E0.6 (migration initiale) et E0.7 (commandes `kimoko`) explicitées | `DATABASE_DESIGN.md` §23 prévoit des objets de base dès E0 ; `make seed` exige `seed-dev` dès E0 |
| ROAD-04 | Tâche E9.4 : jeu d'évaluation de recherche versionné et script de score | Le critère « ≥ 90 % en top 5 » doit être mesurable et rejouable |
| ROAD-05 | Tâche E11.8 : organisation canari et test anti-fuite en CI dès E11 | SEC-19 en production suppose un canari déjà éprouvé |
| ROAD-06 | Tâche E15.6 : chaîne de mise en production | Regrouper les exigences DEP et SEC propres à `prod` |
| ROAD-07 | Définition d'« utilisateur actif » : au moins une action authentifiée dans les 30 derniers jours | Le document global ne la définissait pas ; à confirmer par Gael |
| ROAD-08 | Préparation de chaque phase (E2x.0a à E2x.0d) avant le premier epic | Les tables et endpoints réservés n'ont pas encore de définition dans le pack |
