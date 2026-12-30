# DATABASE_DESIGN.md — Conception des bases de données de Kimoko

> **Pack Claude Code**, fichier 4/8 · **Version** 1.0 — 30/11/2026 · **Emplacement** : `docs/DATABASE_DESIGN.md`
> **Dérivé de** : `docs/dossier-technique.md` (§5.3, §5.5, §6, §11.5) ; aligné sur `ARCHITECTURE.md` (ARCH-01 à 07) et `DOMAIN_MODEL.md` (DOM-01 à 15).
> **Lire avant de** : écrire une migration, un modèle ORM, un dépôt (`repositories/`), une requête SQL, un trigger, une politique RLS ou un `GRANT`.

Ce document est la **référence du schéma**. Les DDL ci-dessous sont des **spécifications de conception** à traduire en migrations Alembic : les noms, types, contraintes, triggers, politiques RLS et droits doivent être respectés. Ils ne contiennent aucune logique applicative.

**Marqueurs** : ✅ décision de Gael · 🟡 H-xx hypothèse du dossier technique · 🔷 ARCH-xx / DOM-xx précisions des fichiers précédents du pack · 🔷 **DB-xx** précision apportée par ce document (à reporter dans un ADR au moment de l'epic concerné).

---

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Conventions](#2-conventions)
3. [Rôles PostgreSQL et droits](#3-rôles-postgresql-et-droits)
4. [Isolation par organisation (RLS)](#4-isolation-par-organisation-rls)
5. [Types énumérés](#5-types-énumérés)
6. [Base privée — identité et organisations](#6-base-privée--identité-et-organisations)
7. [Base privée — fichiers](#7-base-privée--fichiers)
8. [Base privée — documents, pages, blocs](#8-base-privée--documents-pages-blocs)
9. [Base privée — provenance : sources, statuts, consentements](#9-base-privée--provenance--sources-statuts-consentements)
10. [Base privée — scellement, clés, texte reconnu, retrait](#10-base-privée--scellement-clés-texte-reconnu-retrait)
11. [Base privée — import](#11-base-privée--import)
12. [Base privée — publication](#12-base-privée--publication)
13. [Base privée — socle : journal, outbox, idempotence, intégrité, notifications](#13-base-privée--socle--journal-outbox-idempotence-intégrité-notifications)
14. [Triggers](#14-triggers)
15. [Vues](#15-vues)
16. [Base publique `kimoko_public`](#16-base-publique-kimoko_public)
17. [Recherche plein texte](#17-recherche-plein-texte)
18. [Données de référence et amorçage](#18-données-de-référence-et-amorçage)
19. [Tables réservées des phases 2 à 4](#19-tables-réservées-des-phases-2-à-4)
20. [Migrations](#20-migrations)
21. [Requêtes et index : règles de performance](#21-requêtes-et-index--règles-de-performance)
22. [Tests de la base](#22-tests-de-la-base)
23. [Ordre de création par epic](#23-ordre-de-création-par-epic)
24. [Précisions DB-xx](#24-précisions-db-xx)

---

## 1. Vue d'ensemble

| Base | Schéma | Contenu | Écrivains | Lecteurs |
|---|---|---|---|---|
| `kimoko_private` | `app` | Tout le domaine privé : organisations, documents, pages, blocs, sources, consentements, scellement, publication (côté privé), journal, outbox | `app_rw` (api, workers) | `app_rw` |
| `kimoko_private` | `procrastinate` | Tables de la file de tâches (gérées par Procrastinate) | `app_rw` | `app_rw` |
| `kimoko_public` | `pub` | **Uniquement** ce qui est publié, dénormalisé pour la lecture ; reconstructible depuis la base privée | `publisher_writer` (worker-publisher) | `public_reader` (public-api) |

En pilote, les deux bases sont sur **la même instance PostgreSQL 16** ; aucun rôle n'a de droit sur les deux bases à la fois, sauf `app_owner` pour les migrations (voir `ARCHITECTURE.md` §3.3–3.4).

Extensions : `pgcrypto`, `unaccent`, `pg_trgm`, `btree_gist` (privée et publique). `pgvector` n'est **pas** activée en phase 1.

---

## 2. Conventions

| Sujet | Règle |
|---|---|
| Langue | Identifiants en anglais, `snake_case` ; tables au **singulier** |
| Clé primaire | `id uuid`, **UUIDv7** générée par l'application (`core.ids`) ; jamais de `serial` ni de `gen_random_uuid()` par défaut |
| Organisation | Toute table de contenu porte `organization_id uuid NOT NULL` + RLS (§4) |
| Dates | `*_at timestamptz` (UTC) ; dates métier sans heure en `date` |
| Personnes | `*_by uuid REFERENCES app.app_user(id)` |
| Colonnes communes | `id`, `organization_id`, `created_at`, `created_by`, `updated_at` quand elles ont un sens |
| États | Types `ENUM` PostgreSQL (§5) ; listes évolutives en **tables de référence** |
| Empreintes | `char(64)`, SHA-256 hexadécimal minuscule, calculé sur le **clair** |
| JSON | `jsonb` ; jamais de contenu documentaire dans un `jsonb` de journal ou d'événement |
| Texte riche | `block.text_content jsonb` (ProseMirror) + `block.text_plain text` (recalculé côté serveur) |
| Heure par défaut | `DEFAULT now()` autorisé pour les horodatages techniques ; les dates métier sont fournies par `core.clock` |
| Contraintes | `pk_<table>`, `fk_<table>_<col>`, `uq_<table>_<cols>`, `ck_<table>_<règle>`, `ix_<table>_<cols>`, `trg_<table>_<règle>` |
| Préparation au partitionnement | Pas de partitionnement en phase 1 ; les grandes tables (`page`, `block`, `page_text`, `audit_log`, futures `passage`) gardent `organization_id` dans leurs index principaux pour permettre un partitionnement `HASH (organization_id)` ultérieur |

Les DDL ci-dessous sont écrits avec `SET search_path = app` (base privée) ; les noms complets sont `app.<table>`.

---

## 3. Rôles PostgreSQL et droits

### 3.1 Rôles

| Rôle | Type | Utilisé par | Propriétés |
|---|---|---|---|
| `app_owner` | propriétaire | conteneur `migrate` | Propriétaire des schémas `app`, `procrastinate` et `pub`. `NOLOGIN` en production hors migrations 🔷 DB-01. Soumis à RLS (`FORCE`). |
| `app_rw` | connexion | `api`, `worker-default`, `worker-ingest`, `worker-publisher` | `LOGIN NOSUPERUSER NOBYPASSRLS`. Aucun droit sur `kimoko_public`. |
| `publisher_writer` | connexion | `worker-publisher` uniquement | `LOGIN NOBYPASSRLS`. Droits d'écriture sur `pub` ; **aucun** droit sur `kimoko_private`. |
| `public_reader` | connexion | `public-api` uniquement | `LOGIN`. `SELECT` sur `pub` + `INSERT` sur `pub.incoming_report` seulement (ARCH-07). **Aucun** droit sur `kimoko_private`. |

Script d'initialisation : `infra/postgres/init/00-init.sh`, qui applique `init/sql/01-roles.sql` et `init/sql/02-databases.sql` (ADR 0010). Les mots de passe viennent de secrets montés ; jamais en clair dans le dépôt.

Règles de base de données :

```sql
REVOKE ALL ON DATABASE kimoko_private FROM PUBLIC;
REVOKE ALL ON DATABASE kimoko_public  FROM PUBLIC;
GRANT CONNECT ON DATABASE kimoko_private TO app_rw;
GRANT CONNECT ON DATABASE kimoko_public  TO publisher_writer, public_reader;
-- app_rw n'a pas CONNECT sur kimoko_public ; publisher_writer et public_reader n'ont pas CONNECT sur kimoko_private.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
```

### 3.2 Matrice des droits de `app_rw` (base privée)

Par défaut **aucun** droit ; chaque migration qui crée une table accorde explicitement ce qui suit. Les tables « ajout seul » n'ont ni `UPDATE` ni `DELETE`.

| Table | SELECT | INSERT | UPDATE | DELETE | Remarque |
|---|---|---|---|---|---|
| `organization` | ✔ | ✔ | ✔ | — | |
| `app_user` | ✔ | ✔ | ✔ | — | Désactivation par `disabled_at` |
| `role`, `source_type`, `validation_transition_rule` | ✔ | — | — | — | Référence (modifiée par migration) |
| `membership`, `membership_role`, `platform_role`, `document_member` | ✔ | ✔ | ✔ | ✔ (`membership_role`, `platform_role`) | Révocation par `revoked_at` |
| `file_object` | ✔ | ✔ | colonnes `scan_state`, `format_details` | — | |
| `document` | ✔ | ✔ | ✔ | — | Triggers §14 |
| `page` | ✔ | ✔ | ✔ | ✔ | Triggers : seuls les brouillons sont modifiables / supprimables |
| `block`, `block_source` | ✔ | ✔ | ✔ | ✔ | Idem |
| `source` | ✔ | ✔ | ✔ | — | |
| `status_change` | ✔ | ✔ | — | — | Ajout seul |
| `consent` | ✔ | ✔ | colonne `revoked_at` | brouillons (trigger) | ADR 0026 |
| `page_seal` | ✔ | ✔ | — | — | Ajout seul |
| `page_key` | ✔ | ✔ | colonnes `wrapped_dek`, `shredded_at`, `shredded_by` | — | Effacement cryptographique |
| `page_text` | ✔ | ✔ | colonne `is_current` | — | |
| `block_derivative` | ✔ | ✔ | — | — | Ajout seul (E6.3a, ADR 0043) |
| `page_withdrawal` | ✔ | ✔ | colonnes d'approbation, d'exécution et `cancelled_at` | — | |
| `document_export` | ✔ | ✔ | colonnes d'état (`state`, `file_id`, `package_sha256`, `size_bytes`, `error_code`, `ready_at`, `expires_at`, `ended_at`) | — | E13.4a, ADR 0093 ; politiques restrictives « demandeur seul » |
| `imported_file`, `import_page_preview` | ✔ | ✔ | ✔ | — | |
| `publication_request`, `publication_scope_item`, `publication_authorization`, `publication_check_run` | ✔ | ✔ | `publication_request` : état et options ; `publication_check_run` : fin de campagne ; aucune sur les deux autres | `publication_scope_item` (périmètre d'un brouillon) | E10.1, E10.2a |
| `publication` | ✔ | ✔ | colonnes `state`, `ended_at` | — | E11.2a, ADR 0067 |
| `publication_page` | ✔ | ✔ | colonne `withdrawn_at` | — | E11.2a, ADR 0067 |
| `public_representation` | ✔ | ✔ | colonne `deleted_at` | — | E11.2a, ADR 0067 |
| `publication_check_result` | ✔ | ✔ | colonnes `overridden_by`, `overridden_at`, `override_reason` | — | |
| `publication_history` | ✔ | ✔ | — | — | Ajout seul (`trg_a_append_only`, R17) |
| `publication_report` | ✔ | ✔ | colonnes de traitement | — | |
| `publication_policy` | ✔ | ✔ | ✔ | — | Règles d'organisation ; règles globales via le service de plateforme |
| `audit_log` | ✔ | ✔ | — | — | Ajout seul (INV-6) |
| `outbox_event` | ✔ | ✔ | colonnes `dispatched_at`, `attempts`, `last_error` | ✔ (purge, DB-21) | |
| `processed_event` | ✔ | ✔ | — | ✔ (purge > 90 j) | |
| `idempotency_key` | ✔ | ✔ | — | ✔ (purge > 7 j) | |
| `fixity_check` | ✔ | ✔ | — | — | Ajout seul |
| `processing_register` | ✔ | ✔ | ✔ | ✔ | `DELETE` depuis E13.5a (remplacement par différence, ADR 0096) |
| `invitation` | ✔ | ✔ | ✔ | ✔ (purge des expirées) | `trg_invitation_purge_only` refuse de supprimer une invitation acceptée ou encore valide (E2.4b, `identity.cleanup_invitations`) |
| `notification` | ✔ | ✔ | colonne `read_at` | ✔ (purge) | `trg_notification_read_once` (lue une fois), `trg_notification_purge_only` (lues depuis plus de 180 jours seulement) ; politiques restrictives « destinataire seul » (E2.6) |

Les droits par colonne s'écrivent `GRANT UPDATE (col1, col2) ON table TO app_rw;`.

### 3.3 Base publique

```sql
GRANT USAGE ON SCHEMA pub TO publisher_writer, public_reader;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA pub TO publisher_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA pub TO public_reader;
REVOKE SELECT ON pub.incoming_report FROM public_reader;          -- ARCH-07 : écriture seule
GRANT INSERT ON pub.incoming_report TO public_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA pub GRANT SELECT ON TABLES TO public_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE app_owner IN SCHEMA pub
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO publisher_writer;
```

---

## 4. Isolation par organisation (RLS)

### 4.1 Principe

- **Toutes** les tables portant `organization_id` ont `ENABLE ROW LEVEL SECURITY` **et** `FORCE ROW LEVEL SECURITY`.
- Chaque transaction applicative commence par `SET LOCAL app.current_org_id = '<uuid>'` et `SET LOCAL app.current_user_id = '<uuid>'` (`UnitOfWork`).
- Sans organisation fixée, une requête sur une table de contenu ne voit **aucune ligne** (et ne peut rien insérer). Seule exception, en lecture : dans le périmètre personnel (`app.user_scope = 'on'`), un utilisateur voit ses propres adhésions (§4.4, H-25).
- La RLS garantit **l'isolation entre organisations** (INV-5). Les règles plus fines (brouillons visibles de leur seul auteur R1, `internal_visibility` H-21, quarantaine H-02) sont appliquées par `AccessPolicy.filter_query()` **dans la requête SQL** (INV-4), pas par la RLS 🔷 DB-02.

### 4.2 Fonction d'aide et politique type

```sql
-- E1.4 (DB-04) : NULL en contexte de plateforme, même si une organisation a été fixée par erreur.
CREATE FUNCTION app.current_org() RETURNS uuid
  LANGUAGE sql STABLE PARALLEL SAFE
  AS $$ SELECT CASE WHEN current_setting('app.platform_scope', true) = 'on' THEN NULL
                    ELSE NULLIF(current_setting('app.current_org_id', true), '')::uuid END $$;

CREATE FUNCTION app.current_app_user() RETURNS uuid
  LANGUAGE sql STABLE PARALLEL SAFE
  AS $$ SELECT NULLIF(current_setting('app.current_user_id', true), '')::uuid $$;

-- Politique type, à répéter pour chaque table de contenu :
ALTER TABLE app.page ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.page FORCE  ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON app.page
  USING      (organization_id = app.current_org())
  WITH CHECK (organization_id = app.current_org());
```

`current_setting(..., true)` renvoie `NULL` si la variable n'est pas fixée : la condition est alors fausse, aucune ligne n'est visible.

Les migrations appliquent la politique type par l'aide `kimoko.core.migrations.enable_tenant_rls(table)` (ENABLE, FORCE, `tenant_isolation`), au SQL figé. `tests/security/test_rls_tenant_tables.py` lit le catalogue : toute table de `app` portant `organization_id` doit avoir ENABLE, FORCE, `tenant_isolation` sous cette forme exacte et une graine dans `tests/fixtures/tenants.py` ; toute autre table doit figurer parmi les tables globales de §4.3 ; une politique supplémentaire n'est admise qu'en lecture et listée (H-25).

### 4.3 Tables globales (sans RLS)

| Table | Raison | Protection |
|---|---|---|
| `organization` | Annuaire des organisations | Lecture filtrée par l'application ; `settings` lu uniquement pour l'organisation active |
| `app_user` | Identité transverse | Lecture filtrée par l'application (membres de l'organisation active) |
| `role`, `source_type`, `validation_transition_rule` | Référence | Lecture seule |
| `platform_role` | Rôles de plateforme | Service `identity` |
| `publication_policy` (lignes globales, `organization_id IS NULL`) | Règles globales | Politique RLS spécifique §4.4 |
| `outbox_event`, `processed_event` | Distribution des événements (identifiants seulement) | Le dispatcher traite toutes les organisations ; aucune donnée de contenu 🔷 DB-03 |
| `idempotency_key` | Clé par utilisateur | Accès par `(user_id, key)` uniquement ; RLS par utilisateur (`own_idempotency_key`, §13.3) |

### 4.4 Cas particuliers

```sql
-- Règles de contrôle : globales (organization_id NULL) lisibles par tous, règles d'organisation isolées.
CREATE POLICY policy_read ON app.publication_policy FOR SELECT
  USING (organization_id IS NULL OR organization_id = app.current_org());
CREATE POLICY policy_write ON app.publication_policy FOR ALL
  USING (organization_id = app.current_org()) WITH CHECK (organization_id = app.current_org());
-- Les règles globales sont créées par migration ou par le service de plateforme (voir DB-04).

-- Journal : chaîne d'organisation isolée ; chaîne 'platform' (organization_id NULL) accessible
-- seulement quand le contexte de plateforme est explicitement fixé. Deux politiques permissives
-- (combinées par OU) : `tenant_isolation`, de la forme commune à toutes les tables d'organisation,
-- et `platform_chain` (migration 20261203_E2_1_audit_log).
CREATE POLICY tenant_isolation ON app.audit_log
  USING (organization_id = app.current_org())
  WITH CHECK (organization_id = app.current_org());
CREATE POLICY platform_chain ON app.audit_log
  USING (organization_id IS NULL AND current_setting('app.platform_scope', true) = 'on')
  WITH CHECK (organization_id IS NULL AND current_setting('app.platform_scope', true) = 'on');

-- Périmètre personnel (H-25, ADR 0013) : sans organisation et avec app.user_scope = 'on',
-- un utilisateur lit ses propres adhésions dans toutes les organisations. Lecture seule.
CREATE POLICY own_membership ON app.membership FOR SELECT
  USING (app.current_org() IS NULL AND current_setting('app.user_scope', true) = 'on'
         AND app.current_app_user() IS NOT NULL AND user_id = app.current_app_user());
-- Même condition sur app.membership_role, par EXISTS sur app.membership.
```

🔷 **DB-04** — Les opérations de plateforme (règles globales, chaîne d'audit `platform`, supervision) s'exécutent avec `SET LOCAL app.platform_scope = 'on'` **et sans** `app.current_org_id` : elles ne voient donc aucune table de contenu. Seul le service de plateforme (permissions `central_supervisor`, `platform_operator`) peut ouvrir ce contexte. Double garantie (E1.4) : `DbScope` interdit organisation et plateforme ensemble, et `app.current_org()` renvoie `NULL` dès que `app.platform_scope = 'on'` (migration `20261202_E1_4_platform_scope`).

### 4.5 Tâches qui traversent les organisations

Les tâches de plateforme (`storage.fixity_sweep`, `audit.verify_chain`, `publication.expire_due`, `storage.orphan_sweep`, `storage.working_purge`) **itèrent** sur les organisations (table globale `organization`) et ouvrent une transaction par organisation avec `app.current_org_id` fixé. Aucun rôle `BYPASSRLS` n'est utilisé. Les agrégats de supervision passent par les fonctions de §15.3.

### 4.6 Limite connue

La RLS protège contre les **erreurs applicatives** (requête oubliant un filtre, mauvais contexte) ; elle ne protège pas contre une compromission du rôle `app_rw` qui fixerait lui-même une autre organisation. Cette limite est acceptée en phase 1 et documentée dans `SECURITY_MODEL.md`.

---

## 5. Types énumérés

```sql
CREATE TYPE app.document_state            AS ENUM ('in_construction', 'archived', 'sealed');
CREATE TYPE app.document_origin           AS ENUM ('direct', 'import');
CREATE TYPE app.page_state                AS ENUM ('draft', 'archived', 'withdrawn');
CREATE TYPE app.date_precision            AS ENUM ('day', 'month', 'year', 'decade', 'undated');
CREATE TYPE app.block_type                AS ENUM ('text', 'image', 'pdf', 'audio');
CREATE TYPE app.content_status            AS ENUM ('documented_fact', 'interpretation', 'hypothesis',
                                                   'emerging_idea', 'experimental_result');
CREATE TYPE app.content_origin            AS ENUM ('human', 'ai', 'human_ai');
CREATE TYPE app.validation_level          AS ENUM ('proposed', 'under_review', 'validated',
                                                   'contested', 'rejected');            -- H-01
CREATE TYPE app.sensitivity_level         AS ENUM ('none', 'personal_data', 'identifiable_person',
                                                   'community_knowledge', 'restricted', 'sacred');
CREATE TYPE app.consent_type              AS ENUM ('image_rights', 'personal_data', 'community_fpic',
                                                   'author_rights', 'other');
CREATE TYPE app.consent_scope             AS ENUM ('archive_only', 'archive_and_publish', 'educational_use'); -- DB-05
CREATE TYPE app.file_role                 AS ENUM ('block_file', 'archival_rendition', 'import_original',
                                                   'import_rendition', 'manifest', 'ocr_hocr', 'ocr_alto',
                                                   'word_positions', 'transcript', 'thumbnail', 'light_copy',
                                                   'consent_proof', 'check_evidence',
                                                   'export_package');   -- DB-06 ; export_package : E13.4a
CREATE TYPE app.storage_bucket            AS ENUM ('working', 'archive', 'derivatives');
CREATE TYPE app.scan_state                AS ENUM ('pending', 'scanning', 'clean', 'infected',
                                                   'hash_mismatch', 'rejected_type');   -- DB-07
CREATE TYPE app.import_state              AS ENUM ('uploaded', 'scanning', 'converting', 'awaiting_review',
                                                   'accepting', 'accepted', 'rejected', 'failed');  -- E7.1, ADR 0047
CREATE TYPE app.withdrawal_reason         AS ENUM ('legal_obligation', 'personal_data', 'sacred_knowledge');
CREATE TYPE app.publication_request_state AS ENUM ('draft', 'awaiting_authorization', 'authorized', 'checking',
                                                   'needs_correction', 'rejected', 'ready', 'published',
                                                   'suspended', 'withdrawn', 'expired', 'cancelled');
CREATE TYPE app.scope_item_type           AS ENUM ('document', 'page', 'block');
CREATE TYPE app.check_outcome             AS ENUM ('passed', 'failed', 'uncertain', 'error', 'skipped'); -- INV-11
CREATE TYPE app.check_severity            AS ENUM ('blocking', 'warning', 'info');
CREATE TYPE app.publication_state         AS ENUM ('published', 'suspended', 'withdrawn', 'expired');
CREATE TYPE app.report_reason             AS ENUM ('illegal', 'personal_data', 'rights', 'error', 'other');
```

Règle : on **ajoute** des valeurs à un ENUM (`ALTER TYPE … ADD VALUE`), on n'en retire ni n'en renomme jamais (réversibilité : une migration qui ajoute une valeur documente pourquoi son `downgrade` ne la retire pas).

---

## 6. Base privée — identité et organisations

```sql
CREATE TABLE app.organization (
  id                 uuid PRIMARY KEY,
  slug               text NOT NULL CHECK (slug ~ '^[a-z0-9-]{2,64}$'),
  name               text NOT NULL,
  is_main            boolean NOT NULL DEFAULT false,           -- organisation principale ✅
  hosting_country    char(2) NOT NULL CHECK (hosting_country ~ '^[A-Z]{2}$'),  -- ISO 3166-1 alpha-2
  settings           jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(settings) = 'object'),  -- DOMAIN_MODEL §14
  public_profile     jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(public_profile) = 'object'),  -- portail
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_organization_slug UNIQUE (slug)
);
CREATE UNIQUE INDEX uq_organization_one_main ON app.organization (is_main) WHERE is_main;

CREATE TABLE app.app_user (
  id                 uuid PRIMARY KEY,
  keycloak_sub       text NOT NULL UNIQUE,
  display_name       text NOT NULL,
  email              text NOT NULL,
  orcid              text CHECK (orcid ~ '^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$'),
  locale             text NOT NULL DEFAULT 'fr',
  created_at         timestamptz NOT NULL DEFAULT now(),
  disabled_at        timestamptz
);

CREATE TABLE app.role (
  code               text PRIMARY KEY,         -- visitor, author, guest_contributor, archivist, validator,
                                               -- org_admin, central_supervisor, platform_operator
  label_fr           text NOT NULL,
  scope              text NOT NULL CHECK (scope IN ('organization', 'document', 'platform')),
  available_from_phase smallint NOT NULL DEFAULT 1,
  CONSTRAINT uq_role_code_scope UNIQUE (code, scope)            -- cible des clés de portée (E1.5a)
);

CREATE TABLE app.membership (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  user_id            uuid NOT NULL REFERENCES app.app_user(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  revoked_at         timestamptz,
  CONSTRAINT uq_membership_org_user UNIQUE (organization_id, user_id),
  CONSTRAINT uq_membership_id_organization_id UNIQUE (id, organization_id)  -- cible de DB-08
);
CREATE INDEX ix_membership_user_id ON app.membership (user_id);

CREATE TABLE app.membership_role (
  membership_id      uuid NOT NULL,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),   -- DB-08 : pour la RLS
  role_code          text NOT NULL,
  role_scope         text NOT NULL GENERATED ALWAYS AS ('organization') STORED,  -- E1.5a
  granted_by         uuid REFERENCES app.app_user(id),
  granted_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (membership_id, role_code),
  -- E1.5a : seuls les rôles de portée organisation (ni plateforme, ni guest_contributor)
  CONSTRAINT fk_membership_role_role_scope FOREIGN KEY (role_code, role_scope)
    REFERENCES app.role (code, scope),
  -- DB-08 : organization_id ne peut pas diverger de celle de l'adhésion
  CONSTRAINT fk_membership_role_membership FOREIGN KEY (membership_id, organization_id)
    REFERENCES app.membership (id, organization_id)
);
CREATE INDEX ix_membership_role_organization_id_role_code ON app.membership_role (organization_id, role_code);

CREATE TABLE app.platform_role (             -- central_supervisor, platform_operator (sans RLS)
  user_id            uuid NOT NULL REFERENCES app.app_user(id),
  role_code          text NOT NULL,
  role_scope         text NOT NULL GENERATED ALWAYS AS ('platform') STORED,      -- E1.5a
  granted_by         uuid REFERENCES app.app_user(id),
  granted_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, role_code),
  CONSTRAINT fk_platform_role_role_scope FOREIGN KEY (role_code, role_scope)
    REFERENCES app.role (code, scope)
);

CREATE TABLE app.processing_register (       -- registre des traitements
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  name               text NOT NULL,
  purpose            text NOT NULL,
  legal_basis        text NOT NULL,
  data_categories    text[] NOT NULL,
  retention          text NOT NULL,
  updated_at         timestamptz NOT NULL DEFAULT now(),
  updated_by         uuid REFERENCES app.app_user(id)
);
CREATE INDEX ix_processing_register_organization_id ON app.processing_register (organization_id);
-- E13.5a (migration 20261228_E13_5a_processing_register, ADR 0096) : ck_processing_register_{name,purpose,
-- legal_basis,retention}_not_blank (btrim(col) <> ''), ck_processing_register_data_categories_not_empty
-- (cardinality > 0), uq_processing_register_org_name UNIQUE (organization_id, name) ; app_rw reçoit DELETE.

CREATE TABLE app.invitation (                -- E1.5e, H-28, ADR 0016
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  email              text NOT NULL CHECK (email = lower(email) AND email LIKE '_%@_%'),
  subject            text NOT NULL CHECK (subject <> ''),   -- keycloak_sub du compte invité
  roles              text[] NOT NULL CHECK (cardinality(roles) <= 16),  -- accordés à l'acceptation
  status             text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted')),
  invited_by         uuid REFERENCES app.app_user(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  expires_at         timestamptz NOT NULL,                  -- organization.settings invitation.ttl_days
  accepted_at        timestamptz,
  accepted_by        uuid REFERENCES app.app_user(id),
  CHECK ((status = 'accepted') = (accepted_at IS NOT NULL AND accepted_by IS NOT NULL)),
  CHECK (expires_at > created_at)
);
CREATE UNIQUE INDEX uq_invitation_pending_email ON app.invitation (organization_id, email) WHERE status = 'pending';
CREATE INDEX ix_invitation_subject ON app.invitation (subject) WHERE status = 'pending';
```

RLS : `membership`, `membership_role`, `processing_register`, `invitation` (créée dès la migration `20261201_E1_1_identity`, §20.2). Politique en lecture seule `own_membership` sur `membership` et `membership_role` pour le périmètre personnel (migration `20261201_E1_2_own_membership`, H-25, ADR 0013, §4.4). Politique en lecture seule `own_invitation` sur `invitation` : dans le même périmètre personnel, les invitations dont `subject` est le `keycloak_sub` de l'utilisateur courant (migration `20261203_E1_5_invitation`, H-28, ADR 0016). `trg_z_touch_updated_at` sur `organization`, `processing_register` et `invitation`. Purge (migration `20261203_E2_4_invitation_purge`, E2.4b) : `app_rw` reçoit `DELETE` sur `invitation`, borné par `trg_invitation_purge_only` (BEFORE DELETE, message `invitation_not_expired`) qui n'accepte que les invitations `pending` dont `expires_at` est dépassée, et l'index partiel `ix_invitation_expires_at` (`status = 'pending'`) ; la tâche quotidienne `identity.cleanup_invitations` supprime organisation par organisation, sous RLS (§4.5). Les contraintes portent les noms de §2 (`pk_`, `fk_`, `uq_`, `ck_`) dans la migration. Le provisionnement juste à temps (premier appel) crée `app_user` puis l'adhésion `visitor` à l'organisation principale **dans une transaction dont `app.current_org_id` = organisation principale**.

---

## 7. Base privée — fichiers

```sql
CREATE TABLE app.file_object (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  bucket             app.storage_bucket NOT NULL,
  object_key         text NOT NULL,           -- {org_id}/{document_id}/{page_id}/{role}/{sha256}.{ext}
  role               app.file_role NOT NULL,
  media_type         text NOT NULL,           -- détecté par magic bytes
  size_bytes         bigint NOT NULL CHECK (size_bytes >= 0),
  sha256             char(64) NOT NULL,       -- empreinte du clair
  encryption         text NOT NULL DEFAULT 'org_dek'
                     CHECK (encryption IN ('org_dek', 'page_dek', 'none')),
  scan_state         app.scan_state NOT NULL DEFAULT 'pending',     -- DB-07
  format_details     jsonb NOT NULL DEFAULT '{}'::jsonb,            -- {"pdfa":"3b","verapdf":"passed"}, dimensions, durée
  created_at         timestamptz NOT NULL DEFAULT now(),
  created_by         uuid REFERENCES app.app_user(id),
  CONSTRAINT uq_file_object_key UNIQUE (organization_id, bucket, object_key),
  CONSTRAINT ck_file_object_archive_encryption CHECK (bucket <> 'archive' OR encryption = 'page_dek')
);
CREATE INDEX ix_file_object_org_sha ON app.file_object (organization_id, sha256);

CREATE TABLE app.upload (                    -- DB-09 : suivi d'un téléversement multipart
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  purpose            text NOT NULL CHECK (purpose IN ('block_file', 'import', 'consent_proof')),
  filename           text NOT NULL,
  announced_media_type text NOT NULL,
  announced_size     bigint NOT NULL CHECK (announced_size > 0),
  announced_sha256   char(64) NOT NULL,
  s3_upload_id       text NOT NULL,
  working_key        text NOT NULL,
  file_id            uuid REFERENCES app.file_object(id),   -- renseigné à la fin de la vérification
  completed_at       timestamptz,
  expires_at         timestamptz NOT NULL,
  created_at         timestamptz NOT NULL DEFAULT now(),
  created_by         uuid NOT NULL REFERENCES app.app_user(id)
);
```

Règles :
- Un objet du bucket `archive` est toujours chiffré par la clé de sa page (`page_dek`).
- Un fichier n'est référencé par un bloc, un import ou un consentement que si `scan_state = 'clean'` (contrôle applicatif + trigger §14).
- Réalisé en E3.3a (ADR 0021, H-32) : `app.organization_key` (DEK d'organisation enveloppée, une ligne par organisation, sans UPDATE ni DELETE) ; `app.upload` ajoute `part_size` et `scan_state` au DDL ci-dessus, n'est visible que de son créateur (politique RESTRICTIVE) et `app_rw` ne modifie que `file_id`, `scan_state` et `completed_at`.
- `file_object` n'est jamais supprimé ; un fichier de brouillon abandonné reste dans `working` jusqu'à la purge (§13.6).
- Réalisé en E5.7b (ADR 0038, migration `e5_7b_private_working_purge`) : `file_object.purged_at timestamptz` (l'objet de `working` a été supprimé, la ligne reste), `ck_file_object_purged` (`working` seulement), index partiel `ix_file_object_purgeable`, `app_rw` reçoit `UPDATE (purged_at)` ; `trg_file_object_purge` (message `file_in_use`) refuse de purger un fichier référencé par un bloc, une page ou un consentement.
- Réalisé en E3.1a : `app_rw` n'a que `SELECT`, `INSERT` et `UPDATE (scan_state, format_details)` ; `scan_state` ne quitte jamais un état final (`file_scan_state_final`) et ne revient pas à `pending` ; contraintes ajoutées : `ck_file_object_sha256` (hexadécimal minuscule), `ck_file_object_key` (relative, sans `..`), `ck_file_object_details`.

---

## 8. Base privée — documents, pages, blocs

```sql
CREATE TABLE app.document (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  slug                   text NOT NULL CHECK (slug ~ '^[a-z0-9-]{2,96}$'),     -- stable après 1re page archivée (DOM-01)
  title                  text NOT NULL CHECK (length(title) BETWEEN 1 AND 500),
  description            text,
  author_id              uuid NOT NULL REFERENCES app.app_user(id),
  is_institutional       boolean NOT NULL DEFAULT false,
  origin                 app.document_origin NOT NULL,
  state                  app.document_state NOT NULL DEFAULT 'in_construction',  -- dérivé (R8), trigger
  internal_visibility    text NOT NULL DEFAULT 'org'
                         CHECK (internal_visibility IN ('org', 'restricted')),   -- H-21
  language               text NOT NULL DEFAULT 'fr',
  category               text,
  doc_type               text,
  continues_document_id  uuid REFERENCES app.document(id),                       -- H-10, même organisation (DOM-02, trigger)
  next_page_number       integer NOT NULL DEFAULT 1 CHECK (next_page_number >= 1), -- INV-2
  sealed_at              timestamptz,
  sealed_by              uuid REFERENCES app.app_user(id),
  created_at             timestamptz NOT NULL DEFAULT now(),
  created_by             uuid NOT NULL REFERENCES app.app_user(id),
  updated_at             timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_document_org_slug UNIQUE (organization_id, slug),
  CONSTRAINT ck_document_sealed CHECK ((state = 'sealed') = (sealed_at IS NOT NULL)),
  CONSTRAINT ck_document_sealed_by CHECK ((sealed_at IS NULL) = (sealed_by IS NULL)),
  CONSTRAINT ck_document_not_self_continuation CHECK (continues_document_id IS DISTINCT FROM id)
);
CREATE INDEX ix_document_org_author ON app.document (organization_id, author_id);
CREATE INDEX ix_document_org_state  ON app.document (organization_id, state);

CREATE TABLE app.document_member (           -- contributeurs invités (H-08)
  document_id        uuid NOT NULL REFERENCES app.document(id),
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  user_id            uuid NOT NULL REFERENCES app.app_user(id),
  role_code          text NOT NULL REFERENCES app.role(code) CHECK (role_code = 'guest_contributor'),
  invited_by         uuid NOT NULL REFERENCES app.app_user(id),
  invited_at         timestamptz NOT NULL DEFAULT now(),
  revoked_at         timestamptz,
  PRIMARY KEY (document_id, user_id)
);

CREATE TABLE app.page (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  document_id        uuid NOT NULL REFERENCES app.document(id),
  state              app.page_state NOT NULL DEFAULT 'draft',
  number             integer CHECK (number >= 1),        -- NULL tant que draft ; définitif (R6)
  draft_position     integer,                            -- ordre des brouillons (H-07)
  title              text NOT NULL DEFAULT '',
  section_label      text,                               -- H-07
  page_date_start    date,
  page_date_end      date,
  date_precision     app.date_precision NOT NULL DEFAULT 'undated',
  author_label       text,
  unsourced_accepted boolean NOT NULL DEFAULT false,     -- R5
  corrects_page_id   uuid REFERENCES app.page(id),       -- erratum (R3, DOM-03 par trigger)
  archival_file_id   uuid REFERENCES app.file_object(id),
  draft_hash         char(64),
  sealed_hash        char(64),
  archived_at        timestamptz,
  archived_by        uuid REFERENCES app.app_user(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  created_by         uuid NOT NULL REFERENCES app.app_user(id),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_page_document_number UNIQUE (document_id, number),
  CONSTRAINT ck_page_number_iff_not_draft CHECK ((state = 'draft') = (number IS NULL)),
  CONSTRAINT ck_page_draft_position CHECK ((state = 'draft') = (draft_position IS NOT NULL)),
  CONSTRAINT ck_page_sealed_fields CHECK (state = 'draft' OR (sealed_hash IS NOT NULL AND archived_at IS NOT NULL
                                          AND archived_by IS NOT NULL AND archival_file_id IS NOT NULL)),
  CONSTRAINT ck_page_dates CHECK (page_date_end IS NULL OR page_date_start IS NULL OR page_date_end >= page_date_start),
  CONSTRAINT ck_page_undated CHECK (date_precision <> 'undated' OR (page_date_start IS NULL AND page_date_end IS NULL)),
  CONSTRAINT ck_page_not_self_erratum CHECK (corrects_page_id IS DISTINCT FROM id)
);
CREATE UNIQUE INDEX uq_page_document_draft_position ON app.page (document_id, draft_position)
  WHERE state = 'draft';                               -- DB-10 (réordonnancement en transaction, voir §21)
CREATE INDEX ix_page_org_doc_number ON app.page (organization_id, document_id, number);
CREATE INDEX ix_page_org_dates      ON app.page (organization_id, page_date_start) WHERE state = 'archived';
CREATE INDEX ix_page_corrects       ON app.page (corrects_page_id) WHERE corrects_page_id IS NOT NULL;

CREATE TABLE app.block (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  page_id            uuid NOT NULL REFERENCES app.page(id),
  position           integer NOT NULL CHECK (position >= 1),
  type               app.block_type NOT NULL,
  text_content       jsonb,                   -- ProseMirror (type text)
  text_plain         text,                    -- recalculé côté serveur
  file_id            uuid REFERENCES app.file_object(id),
  caption            text,
  language           text NOT NULL DEFAULT 'fr',          -- BCP 47 (H-16)
  status             app.content_status NOT NULL DEFAULT 'documented_fact',
  origin             app.content_origin NOT NULL DEFAULT 'human',
  validation_level   app.validation_level NOT NULL DEFAULT 'proposed',
  validated_by       uuid REFERENCES app.app_user(id),
  validated_at       timestamptz,
  sensitivity        app.sensitivity_level NOT NULL DEFAULT 'none',
  sacred_archive_requested boolean NOT NULL DEFAULT false, -- DB-11 : « à la demande de la communauté »
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_block_page_position UNIQUE (page_id, position) DEFERRABLE INITIALLY DEFERRED,
  CONSTRAINT ck_block_text   CHECK ((type = 'text') = (text_content IS NOT NULL)),
  CONSTRAINT ck_block_file   CHECK ((type <> 'text') = (file_id IS NOT NULL)),
  CONSTRAINT ck_block_ai_not_self_validated
             CHECK (NOT (origin = 'ai' AND validation_level = 'validated' AND validated_by IS NULL)), -- INV-7
  CONSTRAINT ck_block_validated_fields
             CHECK (validation_level NOT IN ('validated', 'rejected') OR validated_by IS NOT NULL),     -- DB-12
  CONSTRAINT ck_block_sacred_request CHECK (sensitivity = 'sacred' OR NOT sacred_archive_requested)
);
CREATE INDEX ix_block_org_page ON app.block (organization_id, page_id, position);
CREATE INDEX ix_block_text_trgm ON app.block USING gin (text_plain gin_trgm_ops);  -- recherche des brouillons
```

RLS : `document`, `document_member`, `page`, `block`.

Implémentation (E4.1a, migration `e4_1a_private_documents`) : clés composites `uq_document_id_org`, `uq_page_id_org`, `uq_block_id_org` et clés étrangères composites `(…_id, organization_id)` (`fk_document_continues`, `fk_document_member_document`, `fk_page_document`, `fk_page_corrects`, `fk_block_page`) : une ligne ne peut jamais viser une ligne d'une autre organisation (les contrôles de clé étrangère contournent la RLS). Contraintes nommées `ck_document_*`, `ck_page_*`, `ck_block_*` ; index des clés étrangères ajoutés. Triggers livrés : `trg_a_page_insert_position` (brouillon sans numéro, document non scellé ; l'organisation du document relève de la clé étrangère composite, pour que la RLS refuse avant ce trigger), `trg_page_erratum_target`, `trg_document_next_number`, `trg_document_slug_stable`, `trg_document_continuation_org`, `trg_block_file_clean`, `trg_z_touch_updated_at`. Les triggers d'immutabilité (`trg_a_page_immutable`, `trg_block_immutable`, `trg_block_source_immutable`), `trg_document_state` et `trg_documented_fact_requires_source` arrivent en E5, `trg_document_sealed` en E8 (ROADMAP). `app_rw` : `SELECT, INSERT, UPDATE` sur `document` et `document_member`, plus `DELETE` sur `page` et `block` (§3.2). Tant que E5 n'est pas livré, aucun service ne sort une page de l'état `draft`.

Implémentation (E4.3, migration `e4_3_private_page_touch`) : `trg_block_touch_page` (§14). Réordonnancement des brouillons (DB-10) : les pages déplacées prennent l'opposé de leur position puis la nouvelle, dans la même transaction, sous le verrou du document.

---

## 9. Base privée — provenance : sources, statuts, consentements

```sql
CREATE TABLE app.source_type (               -- typologie ✅ (référence, sans RLS)
  code               text PRIMARY KEY,
  label_fr           text NOT NULL,
  sort_order         smallint NOT NULL
);

CREATE TABLE app.source (
  id                    uuid PRIMARY KEY,
  organization_id       uuid NOT NULL REFERENCES app.organization(id),
  source_type_code      text NOT NULL REFERENCES app.source_type(code),
  type_confirmed_by     uuid REFERENCES app.app_user(id),
  type_confirmed_at     timestamptz,
  reference_text        text NOT NULL,
  csl_json              jsonb,
  url                   text,
  archived_page_id      uuid REFERENCES app.page(id),     -- doit être une page archivée (trigger §14)
  passage_locator       jsonb,                            -- {"block_id":…, "start":…, "end":…}
  author_identified     boolean,
  date_known            boolean,
  corroboration_count   integer NOT NULL DEFAULT 0,       -- calculé (phase 2)
  contradiction_count   integer NOT NULL DEFAULT 0,       -- calculé (phase 2)
  created_at            timestamptz NOT NULL DEFAULT now(),
  created_by            uuid NOT NULL REFERENCES app.app_user(id),
  CONSTRAINT ck_source_confirmation CHECK ((type_confirmed_by IS NULL) = (type_confirmed_at IS NULL))
);
CREATE INDEX ix_source_org_archived_page ON app.source (organization_id, archived_page_id)
  WHERE archived_page_id IS NOT NULL;

CREATE TABLE app.block_source (
  block_id           uuid NOT NULL REFERENCES app.block(id),
  source_id          uuid NOT NULL REFERENCES app.source(id),
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  locator            text,
  PRIMARY KEY (block_id, source_id)
);
CREATE INDEX ix_block_source_source ON app.block_source (source_id);

CREATE TABLE app.status_change (             -- R19, ajout seul
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  object_type        text NOT NULL,          -- 'block' (ph. 1) ; 'entity', 'relation', 'contribution', 'idea' (ph. 2+)
  object_id          uuid NOT NULL,
  field              text NOT NULL CHECK (field IN ('status', 'validation_level', 'origin')),
  old_value          text,
  new_value          text NOT NULL,
  reason             text NOT NULL CHECK (length(reason) >= 3),
  changed_by         uuid NOT NULL REFERENCES app.app_user(id),       -- toujours une personne
  changed_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_status_change_obj ON app.status_change (organization_id, object_type, object_id, changed_at);

CREATE TABLE app.validation_transition_rule (    -- H-01, valeurs initiales DOM-08 (§18)
  from_level         app.validation_level NOT NULL,
  to_level           app.validation_level NOT NULL,
  required_role      text NOT NULL REFERENCES app.role(code),
  requires_source    boolean NOT NULL DEFAULT false,     -- ex. contestation (phase 2)
  PRIMARY KEY (from_level, to_level, required_role),
  CONSTRAINT ck_transition_distinct CHECK (from_level <> to_level)
);

CREATE TABLE app.consent (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  page_id            uuid REFERENCES app.page(id),
  block_id           uuid REFERENCES app.block(id),
  subject_kind       text NOT NULL CHECK (subject_kind IN ('person', 'community')),
  subject_label_enc  bytea NOT NULL,          -- DB-13 : nom chiffré par l'application
  consent_type       app.consent_type NOT NULL,
  scope              app.consent_scope NOT NULL,
  proof_file_id      uuid REFERENCES app.file_object(id),
  declared_by        uuid NOT NULL REFERENCES app.app_user(id),
  given_at           date,
  expires_at         date,
  revoked_at         timestamptz,
  revoked_by         uuid REFERENCES app.app_user(id),
  local_contexts_label text,
  created_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_consent_target CHECK (page_id IS NOT NULL OR block_id IS NOT NULL),
  CONSTRAINT ck_consent_fpic_proof CHECK (consent_type <> 'community_fpic' OR proof_file_id IS NOT NULL),
  CONSTRAINT ck_consent_community_kind CHECK (consent_type <> 'community_fpic' OR subject_kind = 'community'),
  CONSTRAINT ck_consent_revocation CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
  CONSTRAINT ck_consent_dates CHECK (expires_at IS NULL OR given_at IS NULL OR expires_at >= given_at)
);
CREATE INDEX ix_consent_org_page  ON app.consent (organization_id, page_id)  WHERE page_id IS NOT NULL;
CREATE INDEX ix_consent_org_block ON app.consent (organization_id, block_id) WHERE block_id IS NOT NULL;
```

RLS : `source`, `block_source`, `status_change`, `consent`. Un consentement peut être **ajouté** après l'archivage (pour permettre une publication) ; il n'est jamais modifié, seulement révoqué.

Implémentation (E4.1b, migration `e4_1b_private_provenance`) : types `consent_type` et `consent_scope` ; `source_type` (7 lignes) et `validation_transition_rule` (8 lignes DOM-08) en lecture seule pour `app_rw` ; clés étrangères composites `fk_source_archived_page`, `fk_block_source_block`, `fk_block_source_source`, `fk_consent_page`, `fk_consent_block` ; `ck_source_url` (`http(s)://` seulement, l'URL n'est jamais récupérée par le serveur, SEC-03), `ck_source_reference` (1 à 4 000 caractères), `ck_status_change_field`, `ck_status_change_reason`, `ck_consent_subject_kind`. Triggers : `trg_source_archived_page`, `trg_a_consent_immutable` (UPDATE limité à `revoked_at`/`revoked_by`, une seule fois, DELETE interdit), `trg_a_append_only` + `trg_a_append_only_truncate` sur `status_change`. Droits : `source` SELECT/INSERT/UPDATE ; `block_source` + DELETE ; `status_change` et `consent` SELECT/INSERT (+ UPDATE de `revoked_at`, `revoked_by` pour `consent`). `trg_block_source_immutable` et `trg_documented_fact_requires_source` arrivent en E5.

E4.5a (`e4_5a_private_source_touch`) : `trg_block_source_touch_page` touche la page quand une citation change (API-03) ; `app.touch_block_page` ne touche plus que les brouillons.

E4.5c (`e4_5c_private_draft_consents`) : suppression des consentements d'un brouillon (ADR 0026), `trg_consent_same_page` (un consentement de bloc porte la page du bloc, `consent_page_mismatch`), `trg_consent_touch_page` (API-03) ; `app_rw` reçoit `DELETE` sur `consent`.

---

## 10. Base privée — scellement, clés, texte reconnu, retrait

```sql
CREATE TABLE app.page_seal (                 -- ajout seul
  page_id            uuid PRIMARY KEY REFERENCES app.page(id),
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  manifest_file_id   uuid NOT NULL REFERENCES app.file_object(id),
  manifest_sha256    char(64) NOT NULL,       -- = page.sealed_hash (trigger)
  manifest_version   smallint NOT NULL DEFAULT 1,
  hash_algorithm     text NOT NULL DEFAULT 'sha256',
  sealed_at          timestamptz NOT NULL,
  sealed_by          uuid NOT NULL REFERENCES app.app_user(id),
  tsa_token          bytea,                   -- RFC 3161 (phase 2, H-17) ; colonne ajoutable plus tard si préféré
  audit_entry_id     uuid NOT NULL
);

CREATE TABLE app.page_key (                  -- H-02 : DEK par page
  page_id            uuid PRIMARY KEY REFERENCES app.page(id),
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  kek_ref            text NOT NULL,           -- 'transit/keys/org-<id>:v3'
  wrapped_dek        bytea,                   -- NULL après effacement cryptographique
  shredded_at        timestamptz,
  shredded_by        uuid REFERENCES app.app_user(id),
  CONSTRAINT ck_page_key_shred CHECK ((wrapped_dek IS NULL) = (shredded_at IS NOT NULL)),
  CONSTRAINT ck_page_key_shred_by CHECK ((shredded_at IS NULL) = (shredded_by IS NULL))
);

CREATE TABLE app.page_text (                 -- dérivé recalculable (H-20)
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  page_id            uuid NOT NULL REFERENCES app.page(id),
  block_id           uuid REFERENCES app.block(id),
  engine             text NOT NULL,           -- 'tesseract-5.4:fra', 'faster-whisper-medium', 'native-text'
  engine_version     text NOT NULL,
  is_current         boolean NOT NULL DEFAULT true,
  plain_text         text NOT NULL,
  layout_file_id     uuid REFERENCES app.file_object(id),     -- positions des mots
  quality_score      real CHECK (quality_score IS NULL OR quality_score BETWEEN 0 AND 1),
  search_vector      tsvector GENERATED ALWAYS AS (to_tsvector('app.french_unaccent', plain_text)) STORED,
  created_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_page_text_run UNIQUE (block_id, engine, engine_version)   -- idempotence de la tâche
);
CREATE UNIQUE INDEX uq_page_text_current ON app.page_text (block_id) WHERE is_current;   -- DB-14
CREATE INDEX ix_page_text_fts ON app.page_text USING gin (search_vector) WHERE is_current;
CREATE INDEX ix_page_text_org_page ON app.page_text (organization_id, page_id) WHERE is_current;
CREATE INDEX ix_page_text_quality ON app.page_text (organization_id, quality_score) WHERE is_current;

CREATE TABLE app.page_withdrawal (           -- H-02
  id                    uuid PRIMARY KEY,
  organization_id       uuid NOT NULL REFERENCES app.organization(id),
  page_id               uuid NOT NULL REFERENCES app.page(id),
  reason_code           app.withdrawal_reason NOT NULL,
  reason_text           text NOT NULL,
  public_notice         text NOT NULL,
  requested_by          uuid NOT NULL REFERENCES app.app_user(id),
  requested_at          timestamptz NOT NULL DEFAULT now(),
  approved_by_admin     uuid REFERENCES app.app_user(id),
  approved_by_admin_at  timestamptz,
  approved_by_archivist uuid REFERENCES app.app_user(id),
  approved_by_archivist_at timestamptz,
  executed_at           timestamptz,
  crypto_shred          boolean NOT NULL DEFAULT false,
  cancelled_at          timestamptz,
  CONSTRAINT ck_withdrawal_distinct_approvers
             CHECK (approved_by_admin IS NULL OR approved_by_archivist IS NULL
                    OR approved_by_admin <> approved_by_archivist),
  CONSTRAINT ck_withdrawal_executed_needs_both
             CHECK (executed_at IS NULL OR (approved_by_admin IS NOT NULL AND approved_by_archivist IS NOT NULL)),
  CONSTRAINT ck_withdrawal_shred_reason
             CHECK (NOT crypto_shred OR reason_code IN ('legal_obligation', 'personal_data')),   -- DB-15
  CONSTRAINT ck_withdrawal_not_both CHECK (NOT (executed_at IS NOT NULL AND cancelled_at IS NOT NULL))
);
CREATE UNIQUE INDEX uq_page_withdrawal_open ON app.page_withdrawal (page_id)
  WHERE executed_at IS NULL AND cancelled_at IS NULL;          -- une seule demande ouverte par page
```

« Approbateurs différents du demandeur si possible » (DOMAIN_MODEL §5.10) reste une règle **applicative** (l'impossibilité dépend de l'effectif de l'organisation).

Implémentation E12.4a (ADR 0088, migration `e12_4a_private_page_withdrawal`) :
- Contraintes ajoutées au DDL ci-dessus : `ck_withdrawal_admin_pair` et `ck_withdrawal_archivist_pair` (approbateur et date ensemble), `ck_withdrawal_texts` (textes non vides).
- Clé étrangère composite `(page_id, organization_id)` vers `app.page`.
- Index `ix_page_withdrawal_org_requested` et `ix_page_withdrawal_page`.
- Trigger `trg_page_withdrawal_page` : la page doit être `archived` à l'insertion (`page_not_archived`).
- Trigger `trg_page_withdrawal_once` : page, motif, textes, demandeur et date de demande sont figés ; chaque approbation, `executed_at` et `cancelled_at` s'écrivent une fois ; plus rien ne change après exécution ou annulation (`withdrawal_immutable`).
- Triggers de refus de `DELETE` et `TRUNCATE`, propriétaire compris.
- RLS `tenant_isolation`.
- `app_rw` reçoit `SELECT`, `INSERT` et `UPDATE` limité aux colonnes d'approbation, `executed_at` et `cancelled_at`.
- Pas de colonne d'état : l'état est dérivé des dates.

Implémentation E12.4b (ADR 0089, migration `e12_4b_private_withdrawn_guard`) :
- Trigger `trg_page_withdrawn_approved` (`page` BEFORE UPDATE OF `state`, fonction `app.check_page_withdrawn_approved`, SECURITY INVOKER) : `archived → withdrawn` exige une ligne `page_withdrawal` de la même organisation pour cette page, avec les deux approbations et sans `cancelled_at` (`withdrawal_not_approved`). `executed_at` n'est pas exigé : le service met la page à `withdrawn` puis écrit `executed_at`, dans la même transaction. La demande est lue sous la RLS de `page_withdrawal`. Seconde garantie, en base, de la seule écriture sur une page archivée (INV-1, H-02), à côté de `trg_a_page_immutable`.

RLS : toutes les tables de cette section.

Implémentation (E5.4a, migration `e5_4a_private_page_seal_key`) : `page_seal` et `page_key` seulement (`page_text`, `page_withdrawal`… arrivent avec leurs epics). Clés étrangères composites `fk_page_seal_page` et `fk_page_key_page` `(page_id, organization_id)` vers `page` ; `ck_page_seal_sha256`, `ck_page_seal_version`, `ck_page_seal_algorithm`, `ck_page_key_kek_ref`, `ck_page_key_shred`, `ck_page_key_shred_by` ; `audit_entry_id` sans clé étrangère (le journal est chaîné par organisation). Droits d'`app_rw` : `page_seal` SELECT et INSERT ; `page_key` SELECT, INSERT et UPDATE **par colonne** (`wrapped_dek`, `shredded_at`, `shredded_by`). Triggers : `trg_page_seal_consistency` (BEFORE INSERT : page `archived`, `manifest_sha256 = page.sealed_hash`, fichier manifeste de la même organisation, sinon `seal_mismatch`) ; `trg_a_append_only` et `trg_a_append_only_truncate` sur `page_seal` ; `trg_page_key_shred_once` (seule transition `wrapped_dek` non NULL → NULL, `kek_ref`, `page_id` et `organization_id` immuables, sinon `page_key_immutable`) ; **ajout au pack** `trg_a_page_key_no_delete` et `trg_a_page_key_no_delete_truncate` : une clé n'est jamais supprimée, propriétaire compris (un `DELETE` serait un effacement sans trace). Ordre dans la transaction d'archivage : la page est mise à jour (`state`, `sealed_hash`) **avant** l'insertion du sceau ; la ligne `page_key` est insérée dans la transaction d'archivage, pas au brouillon (ADR 0031, 0035) : la clé est générée avant l'écriture des objets d'archive, et n'est enregistrée qu'avec le commit. Les triggers d'immutabilité de `page`, `block` et `block_source` sont livrés en E5.5. Effacement (E12.4c, migration `e12_4c_private_crypto_shred`, ADR 0091) : `trg_page_key_shred_allowed` limite l'effacement aux pages retirées pour cela ; `app_rw` reçoit `DELETE` sur `page_text` et `block_derivative`, limité par `trg_page_text_erasure` et `trg_block_derivative_erasure` aux pages `withdrawn` à clé effacée.

Implémentation (E6.2, migration `e6_2_private_page_text`) : `page_text` seulement. **Écarts au DDL de référence** : `block_id` est `NOT NULL` (un texte courant par bloc, DB-14 ; un bloc nul rendrait `uq_page_text_run` et `uq_page_text_current` sans effet) ; clés étrangères composites `fk_page_text_page` et `fk_page_text_block` `(…, organization_id)` ; `ck_page_text_quality` et `ck_page_text_engine` (moteur et version jamais vides) ; index `ix_page_text_page` et `ix_page_text_layout_file_id`. Trigger `trg_page_text_consistency` (AFTER INSERT) : la page est `archived`, le bloc lui appartient et le fichier de positions est de la même organisation, sinon `page_text_mismatch` (message d'anomalie, jamais une erreur utilisateur). Droits d'`app_rw` : `SELECT`, `INSERT`, et `UPDATE (is_current)` seulement ; **aucun `DELETE`** : une version précédente reste la trace de ce qu'un ancien moteur a lu (l'effacement d'une page retirée est E12). Relance d'un moteur (E6.4) : mettre `is_current` à `false` sur l'ancienne ligne **avant** d'insérer la nouvelle (`uq_page_text_current`). La table n'appartient pas au scellé (H-20) : aucun trigger d'immutabilité.

Implémentation (E6.3a, migration `e6_3a_private_block_derivative`, ADR 0043) : `block_derivative` **hors du DDL de référence**, qui ne reliait aucun dérivé à son bloc. Colonnes : `id`, `organization_id`, `page_id`, `block_id`, `kind` (`thumbnail` ou `light_copy`), `file_id` (fichier du bucket `derivatives`, de rôle égal à `kind`), `source_sha256` (empreinte du fichier scellé réduit), `engine` (`pillow`, `pypdfium2`), `engine_version`, `created_at` ; clés composites `(page_id, organization_id)` et `(block_id, organization_id)` ; `uq_block_derivative_run` sur `(block_id, kind, engine, engine_version)` ; trigger `trg_block_derivative_consistency` (page `archived`, bloc de la page, fichier de l'organisation, du bucket `derivatives`, du rôle du type). Droits `SELECT`, `INSERT` : aucun `UPDATE`, aucun `DELETE`. Un moteur plus récent ajoute une ligne, le lecteur prend la plus récente d'un type (`created_at`). E6.3b (ADR 0044) : la copie Opus d'un enregistrement est un `light_copy` de moteur `ffmpeg-libopus` (type de média `audio/ogg`), sans changement de schéma.

Usage (E6.1c, ADR 0041) : `layout_file_id` désigne un `file_object` de rôle `word_positions`, dans le bucket `derivatives`, `encryption = 'org_dek'`, `scan_state = 'clean'`, clé `{org}/{page}/word_positions/{sha256}.json` ; `quality_score` y est la moyenne des confiances de l'OCR, `NULL` pour une couche texte (E6.1b) ; pour une transcription (E6.1d, ADR 0042), la probabilité moyenne des mots, et `layout_file_id` désigne le même type de fichier (`word_positions`, `unit: "second"`, mots `{i,t,s,e,p,o}`). Aucune migration.


**Export autonome d'un document** (E13.4a, migration `e13_4a_private_document_export`, ADR 0093, API-06 ; hors du DDL de référence). Type `document_export_state` : `requested`, `building`, `ready`, `failed`, `expired`, `revoked`. Table `document_export` : `id`, `organization_id`, `document_id` (clé composite `(document_id, organization_id)` vers `document`), `requested_by`, `requested_at`, `state`, `file_id` (le ZIP chiffré, `file_object` de rôle `export_package` dans `working`), `package_sha256`, `size_bytes`, `error_code`, `ready_at`, `expires_at`, `ended_at`. Contraintes : `ck_document_export_sha256`, `ck_document_export_size`, `ck_document_export_ready` (un paquet prêt, expiré ou révoqué a son fichier, son empreinte, sa taille et ses dates), `ck_document_export_failed` (`error_code` si et seulement si `failed`), `ck_document_export_ended` (`ended_at` si et seulement si état terminal). `uq_document_export_in_progress` : un export `requested` ou `building` par document et par demandeur. Index `ix_document_export_requester`, `ix_document_export_document`, `ix_document_export_expires_at` (partiels sur `ready` pour les deux derniers). Trigger `trg_document_export_state` : seules transitions `requested → building | failed`, `building → ready | failed`, `ready → expired | revoked` (`export_transition_invalid`) ; la demande ne change jamais, un paquet prêt non plus, un état terminal est définitif (`export_immutable`). `trg_a_document_export_no_delete` (+ `_truncate`) : aucune suppression, propriétaire compris. RLS `tenant_isolation` et politiques restrictives `document_export_requester` (lecture) et `document_export_requester_update` (mise à jour) : le demandeur seul, ou une tâche sans utilisateur fixé. La descente reconstruit `file_role` sans `export_package` (PostgreSQL ne retire pas une valeur d'énumération) et échoue s'il reste un tel fichier.

---

## 11. Base privée — import

```sql
CREATE TABLE app.imported_file (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  document_id            uuid NOT NULL REFERENCES app.document(id),
  original_file_id       uuid NOT NULL REFERENCES app.file_object(id),
  original_format        text NOT NULL,
  rendition_file_id      uuid REFERENCES app.file_object(id),
  conversion_engine      text,                -- 'libreoffice-24.8 + ocrmypdf-16.5'
  state                  app.import_state NOT NULL DEFAULT 'uploaded',
  page_count             integer CHECK (page_count IS NULL OR page_count >= 1),
  unsourced_accepted     boolean NOT NULL DEFAULT false,      -- DOM-10
  error_code             text,                -- jamais de contenu du fichier
  accepted_by            uuid REFERENCES app.app_user(id),
  accepted_at            timestamptz,
  created_at             timestamptz NOT NULL DEFAULT now(),
  created_by             uuid NOT NULL REFERENCES app.app_user(id),
  CONSTRAINT ck_imported_file_accepted CHECK ((state = 'accepted') = (accepted_at IS NOT NULL)),
  -- E7.1 (ADR 0047) : pas de UNIQUE (document_id), voir l'index partiel ci-dessous (R13)
);

CREATE TABLE app.import_page_preview (
  imported_file_id   uuid NOT NULL REFERENCES app.imported_file(id),
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  page_index         integer NOT NULL CHECK (page_index >= 1),
  rendition_file_id  uuid NOT NULL REFERENCES app.file_object(id),
  preview_file_id    uuid NOT NULL REFERENCES app.file_object(id),
  title              text,                    -- DOM-10 : modifiable pendant la revue
  page_date_start    date,
  page_date_end      date,
  date_precision     app.date_precision NOT NULL DEFAULT 'undated',
  sensitivity        app.sensitivity_level NOT NULL DEFAULT 'none',
  reviewed           boolean NOT NULL DEFAULT false,
  created_page_id    uuid REFERENCES app.page(id),           -- renseigné à l'acceptation
  PRIMARY KEY (imported_file_id, page_index)
);
```

RLS : les deux tables.

Implémentation (E7.1, migration `e7_1_private_import`, ADR 0047) : écarts au DDL ci-dessus. (1) `import_state` compte `accepting` (acceptation asynchrone, API-15) : `awaiting_review → accepting → accepted | failed`. (2) `UNIQUE (document_id)` est remplacé par l'index unique partiel `uq_imported_file_active_document` (un import *en cours* par document : `uploaded`, `scanning`, `converting`, `awaiting_review`, `accepting`), parce que R13 permet d'ajouter d'autres fichiers à un document importé non scellé. (3) Clés composites `(document_id, organization_id)`, `(imported_file_id, organization_id)` et `(created_page_id, organization_id)` ; `uq_imported_file_id_org`. (4) Contraintes ajoutées : `ck_imported_file_failed` (un échec dit pourquoi), `ck_imported_file_converted` (représentation, moteur et nombre de pages connus dès `awaiting_review`), `ck_imported_file_accepted_by`, `uq_import_page_preview_created_page` (une page naît d'un seul aperçu), contrôles de dates et de précision comme pour une page. (5) Triggers : `trg_imported_file_insert` (AFTER : `uploaded`, document non scellé, original de rôle `import_original`, de l'organisation), `trg_a_imported_file_transition` (BEFORE UPDATE : transitions du diagramme, états terminaux figés, représentation de rôle `import_rendition`), `trg_import_page_preview_consistency` (AFTER INSERT OR UPDATE : aperçu créé pendant `converting`, fichiers `import_rendition` et `thumbnail`, métadonnées modifiables en `awaiting_review` seulement, `created_page_id` écrit une fois pendant `accepting`). (6) Droits : `SELECT`, `INSERT` ; `UPDATE` par colonne (`state`, `rendition_file_id`, `conversion_engine`, `page_count`, `unsourced_accepted`, `error_code`, `accepted_by`, `accepted_at` ; `title`, dates, `date_precision`, `sensitivity`, `reviewed`, `created_page_id`) ; aucun `DELETE`.

---

## 12. Base privée — publication

```sql
CREATE TABLE app.publication_request (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  document_id            uuid NOT NULL REFERENCES app.document(id),
  state                  app.publication_request_state NOT NULL DEFAULT 'draft',
  include_future_pages   boolean NOT NULL DEFAULT true,            -- R15 ✅
  requested_by           uuid NOT NULL REFERENCES app.app_user(id),
  requested_at           timestamptz NOT NULL DEFAULT now(),
  public_title           text NOT NULL,
  public_description     text,
  download_terms         text NOT NULL DEFAULT 'view_only' CHECK (download_terms IN ('view_only', 'download_allowed')),
  license                text,
  expires_at             timestamptz,
  updated_at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_publication_request_org_doc ON app.publication_request (organization_id, document_id, state);

CREATE TABLE app.publication_scope_item (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  request_id             uuid NOT NULL REFERENCES app.publication_request(id),
  item_type              app.scope_item_type NOT NULL,
  document_id            uuid REFERENCES app.document(id),
  page_id                uuid REFERENCES app.page(id),
  block_id               uuid REFERENCES app.block(id),
  excluded               boolean NOT NULL DEFAULT false,
  CONSTRAINT ck_scope_item_target CHECK (
        (item_type = 'document' AND document_id IS NOT NULL AND page_id IS NULL AND block_id IS NULL)
     OR (item_type = 'page'     AND page_id IS NOT NULL AND block_id IS NULL)
     OR (item_type = 'block'    AND block_id IS NOT NULL))
);
CREATE INDEX ix_scope_item_request ON app.publication_scope_item (request_id);

CREATE TABLE app.publication_authorization (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  request_id             uuid NOT NULL REFERENCES app.publication_request(id),
  authorized_by          uuid NOT NULL REFERENCES app.app_user(id),
  authorized_role        text NOT NULL REFERENCES app.role(code),
  authorized_at          timestamptz NOT NULL DEFAULT now(),
  declaration_version    text NOT NULL,
  declaration_accepted   boolean NOT NULL CHECK (declaration_accepted)
);

CREATE TABLE app.publication_policy (        -- règles de contrôle versionnées
  id                     uuid PRIMARY KEY,                         -- DB-16
  code                   text NOT NULL,       -- 'integrity.hash', 'consent.sacred', ...
  version                integer NOT NULL CHECK (version >= 1),
  organization_id        uuid REFERENCES app.organization(id),     -- NULL = règle globale
  name_fr                text NOT NULL,
  family                 text NOT NULL CHECK (family IN ('integrity', 'scope', 'security', 'privacy',
                                              'hidden_metadata', 'quality', 'identification', 'consent', 'sources')),
  severity               app.check_severity NOT NULL,
  rejects_definitively   boolean NOT NULL DEFAULT false,           -- sacré, virus → rejected
  is_active              boolean NOT NULL DEFAULT true,
  parameters             jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at             timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_publication_policy_global ON app.publication_policy (code, version)
  WHERE organization_id IS NULL;
CREATE UNIQUE INDEX uq_publication_policy_org ON app.publication_policy (organization_id, code, version)
  WHERE organization_id IS NOT NULL;

CREATE TABLE app.publication_check_run (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  request_id             uuid NOT NULL REFERENCES app.publication_request(id),
  page_id                uuid REFERENCES app.page(id),             -- campagne d'une page future (H-03)
  started_at             timestamptz NOT NULL DEFAULT now(),
  finished_at            timestamptz,
  engine_version         text NOT NULL,
  overall_outcome        app.check_outcome
);
CREATE INDEX ix_check_run_request ON app.publication_check_run (organization_id, request_id, started_at);

CREATE TABLE app.publication_check_result (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  run_id                 uuid NOT NULL REFERENCES app.publication_check_run(id),
  policy_id              uuid NOT NULL REFERENCES app.publication_policy(id),
  policy_code            text NOT NULL,       -- dénormalisé pour lecture
  policy_version         integer NOT NULL,
  target_type            text NOT NULL CHECK (target_type IN ('request', 'page', 'block', 'file')),
  target_id              uuid,
  outcome                app.check_outcome NOT NULL,
  severity               app.check_severity NOT NULL,
  details                jsonb NOT NULL DEFAULT '{}'::jsonb,       -- jamais d'extrait de contenu (DB-17)
  evidence_file_id       uuid REFERENCES app.file_object(id),
  overridden_by          uuid REFERENCES app.app_user(id),
  overridden_at          timestamptz,
  override_reason        text,
  CONSTRAINT ck_check_override_only_uncertain CHECK (overridden_by IS NULL OR outcome = 'uncertain'),
  CONSTRAINT ck_check_override_fields CHECK ((overridden_by IS NULL) = (overridden_at IS NULL)
                                         AND (overridden_by IS NULL) = (override_reason IS NULL))
);
CREATE INDEX ix_check_result_run ON app.publication_check_result (run_id);

CREATE TABLE app.publication (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  request_id             uuid NOT NULL UNIQUE REFERENCES app.publication_request(id),
  document_id            uuid NOT NULL REFERENCES app.document(id),
  public_slug            text NOT NULL,
  state                  app.publication_state NOT NULL DEFAULT 'published',
  published_at           timestamptz NOT NULL,
  expires_at             timestamptz,
  download_terms         text NOT NULL,
  ended_at               timestamptz,          -- retrait ou expiration
  CONSTRAINT ck_publication_ended CHECK ((state IN ('withdrawn', 'expired')) = (ended_at IS NOT NULL))
);
CREATE UNIQUE INDEX uq_publication_active_slug ON app.publication (organization_id, public_slug)
  WHERE state IN ('published', 'suspended');   -- DB-18 : un slug réutilisable après retrait
CREATE INDEX ix_publication_expiry ON app.publication (expires_at) WHERE state = 'published';

CREATE TABLE app.publication_page (
  id                     uuid PRIMARY KEY,     -- = pub.page.id
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  publication_id         uuid NOT NULL REFERENCES app.publication(id),
  source_page_id         uuid NOT NULL REFERENCES app.page(id),
  public_number          integer NOT NULL,     -- = page.number (trigger)
  included_block_ids     uuid[] NOT NULL,      -- vide = page entière
  is_full_page           boolean NOT NULL,
  public_sha256          char(64) NOT NULL,
  published_at           timestamptz NOT NULL,
  withdrawn_at           timestamptz,
  CONSTRAINT uq_publication_page UNIQUE (publication_id, source_page_id),
  CONSTRAINT ck_publication_page_full CHECK (is_full_page = (cardinality(included_block_ids) = 0))
);

CREATE TABLE app.public_representation (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  publication_page_id    uuid NOT NULL REFERENCES app.publication_page(id),
  kind                   text NOT NULL CHECK (kind IN ('public_copy', 'light_copy', 'thumbnail',
                                                       'public_text', 'word_positions')),
  public_object_key      text NOT NULL,
  sha256                 char(64) NOT NULL,
  page_count             integer,
  format                 text NOT NULL,
  reused_archival_file   boolean NOT NULL DEFAULT false,  -- R16
  cleaning_policy_version integer NOT NULL,               -- régénération si la règle de nettoyage change
  deleted_at             timestamptz,                      -- H-23
  block_id               uuid REFERENCES app.block(id)     -- média d'un bloc servi à part ; NULL = fichier de la page (E11.3a, ADR 0070, 0071)
);

CREATE TABLE app.publication_history (       -- R17, ajout seul
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  request_id             uuid REFERENCES app.publication_request(id),
  publication_id         uuid REFERENCES app.publication(id),
  event                  text NOT NULL CHECK (event IN ('REQUESTED', 'AUTHORIZED', 'CHECK_FAILED', 'CHECK_OVERRIDDEN',
                                 'PUBLISHED', 'PAGE_ADDED', 'PAGE_REMOVED', 'SUSPENDED', 'RESUMED',
                                 'WITHDRAWN', 'EXPIRED', 'REPORTED', 'CANCELLED',
                                 'UPDATED')),                -- UPDATED : E12.1c2, ADR 0085
  actor_id               uuid REFERENCES app.app_user(id),    -- NULL = système
  occurred_at            timestamptz NOT NULL DEFAULT now(),
  details                jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX ix_publication_history ON app.publication_history (organization_id, publication_id, occurred_at);

CREATE TABLE app.publication_report (        -- H-12, alimenté depuis pub.incoming_report
  id                     uuid PRIMARY KEY,   -- = pub.incoming_report.id
  organization_id        uuid NOT NULL REFERENCES app.organization(id),
  publication_id         uuid NOT NULL REFERENCES app.publication(id),
  public_page_number     integer,
  reason                 app.report_reason NOT NULL,
  message                text,
  reporter_contact_enc   bytea,              -- DB-13 : chiffré
  created_at             timestamptz NOT NULL,
  handled_by             uuid REFERENCES app.app_user(id),
  handled_at             timestamptz,
  resolution             text,
  CONSTRAINT ck_report_handled CHECK ((handled_by IS NULL) = (handled_at IS NULL))
);
```

RLS : toutes les tables de cette section (règles globales de `publication_policy` : §4.4).

Implémentation (E12.2a, migration `e12_2a_private_pub_report`, ADR 0086) : type `app.report_reason` (`illegal`, `personal_data`, `rights`, `error`, `other`) et table `publication_report` au DDL de référence, clé étrangère composite `(publication_id, organization_id)` vers `publication`, `ck_publication_report_message` (≤ 4000) et `ck_publication_report_page` (≥ 1) ; index `ix_publication_report_queue`, `ix_publication_report_publication`, `ix_publication_report_handled_by` (partiel). RLS `ENABLE` et `FORCE`, politique `tenant_isolation`. `app_rw` : `SELECT`, `INSERT`, et `UPDATE` sur `handled_by`, `handled_at`, `resolution`, `reporter_contact_enc` seulement (traitement en E12.2b, effacement du contact par la purge SEC-16, reportée) ; ni `DELETE` ni `TRUNCATE`. Le contact est scellé par la clé de l'organisation (DB-13) ; le message est en clair.

Implémentation (E10.1, migration `e10_1_private_publication`, ADR 0057) : les types `publication_request_state`, `scope_item_type`, `check_outcome` et `check_severity` sont créés ici (`publication_state` viendra avec les tables du publisher, E11.2). Six tables et la vue `v_publication_run_ready` (`security_invoker`), au DDL de référence ; les références à une table de l'organisation sont des clés étrangères composites `(id, organization_id)`. `publication_policy` a `policy_read` et `policy_write` (§4.4) et reçoit les 14 règles globales de la phase 1, version 1, identifiants fixes (uuid5 du code) ; aucune gravité n'est modifiée (`privacy.pii` reste bloquante, à revoir en E10.3). Droits de `app_rw` : lecture et insertion partout ; mise à jour limitée à l'état et aux options d'une demande, à la fin d'une campagne et à la levée d'un résultat ; aucune suppression, aucune mise à jour d'une règle (nouvelle version). Pas de trigger : le changement d'état est de la responsabilité du service (E10.2), la machine à états est dans `publication.domain.request_state`.

Implémentation (E10.4b, migration `e10_4_private_policy_guard`, ADR 0065) : le trigger `trg_publication_policy_guard` (`BEFORE INSERT OR UPDATE` sur `publication_policy`, `WHEN organization_id IS NOT NULL`, tout rôle) compare une règle d'organisation à la dernière version globale du même code et refuse (`P0001`, `MESSAGE` en minuscules) : `policy_unknown_rule` (aucune règle globale de ce code), `policy_family_changed`, `policy_severity_weakened` (`blocking` > `warning` > `info`), `policy_rejection_weakened`, `policy_blocking_disabled` (règle bloquante active désactivée), `policy_inactive_enabled` (règle globale inactive activée, DB-27). Durcir une gravité ou changer des paramètres est permis. `uq_publication_policy_org` refuse deux versions simultanées. Les règles globales ne sont pas touchées par le trigger.

Usage (E10.3a, ADR 0060) : une campagne écrit une ligne `publication_check_run` (moteur `1.0.0`), ses `publication_check_result` (un par cible en défaut, ou un `passed` sur la demande), puis renseigne `finished_at` et `overall_outcome` ; les résultats ne changent plus. Seules les règles globales actives sont lues. `details` ne contient que des compteurs et des codes (DB-17).

Implémentation (E10.2a, migration `e10_2_private_publication_scope`, ADR 0058) : `trg_publication_scope_archived` (§23, oublié en E10.1), aussi pour un élément `excluded`, et `trg_publication_scope_draft` (BEFORE INSERT OR DELETE : le périmètre ne change que tant que la demande est `draft`, `publication_scope_frozen`). Écart au « aucune suppression » ci-dessus : `app_rw` reçoit `DELETE` sur `publication_scope_item`, le périmètre d'un brouillon étant remplacé en bloc.

Implémentation (E11.2a, migration `e11_2a_private_publisher`, ADR 0067) : le type `publication_state` et les quatre tables du publisher (`publication`, `publication_page`, `public_representation`, `publication_history`), au DDL de référence, avec des clés étrangères composites `(id, organization_id)` et la RLS `tenant_isolation`. Ajouts : `ck_publication_download_terms`, `ck_publication_page_sha256`, `ck_public_representation_sha256`, `ck_public_representation_cleaning_version`, index sur les clés étrangères. `trg_publication_page_number` exige une page source `archived`, du document de la publication, de numéro `public_number` (R6). `publication_history` est en ajout seul (`trg_a_append_only`, R17). Droits de `app_rw` : lecture et insertion ; mise à jour limitée à la fin de vie (`publication.state`, `ended_at` ; `publication_page.withdrawn_at` ; `public_representation.deleted_at`) ; aucune suppression (H-23). Pas de trigger de transition : l'état d'une publication est déplacé par le service (E11.3, E12).

Usage (E12.1a, ADR 0083, aucune migration) : le service `PublicationLifecycleService` met à jour `publication.state` et `ended_at` (retrait, expiration) et `publication_request.state`, puis insère `publication_history` : `WITHDRAWN` (acteur = le membre, `details.reason` = le motif de 10 à 1000 caractères, jamais dans le journal) ou `EXPIRED` (sans acteur, `details.expires_at`). Le publisher, lui, met `public_representation.deleted_at` des fichiers de la publication (retrait ou expiration seulement ; enregistrements et empreintes conservés, H-23) ; `publication_page.withdrawn_at` reste réservé au retrait d'une page (H-02).

Usage (E12.3, ADR 0087, aucune migration) : le publisher remplit `publication_page.withdrawn_at` quand un consentement de la page est révoqué, et `public_representation.deleted_at` des fichiers de cette page ; il insère `publication_history` `PAGE_REMOVED` (sans acteur, `details` : `page_id`, `number`, `cause`, `consent_id`). Côté `pub`, la page, ses blocs et ses `search_entry` sont supprimés, les renvois d'erratum vers son numéro effacés, `public_page_count` recompté. Une page retirée n'est plus jamais recopiée (`republish`, `rebuild`, `add_future_page`). Retrait exceptionnel (E12.4b2, ADR 0090) : même écriture privée avec `cause` = `page_withdrawn` et `withdrawal_id` ; côté `pub`, la ligne `pub.page` reste et devient la mention (`is_withdrawn_notice`, `withdrawn_notice`, colonnes de contenu à `NULL`), ses blocs et sa `search_entry` sont supprimés ; `public_page_count` ne compte pas les mentions ; `rebuild` refait la mention à partir de cet historique et de `page_withdrawal.public_notice`. Décision C : `pub.block.is_unsourced` passe à vrai pour un bloc dont toutes les sources désignent des pages retirées.

Migration (E12.1c2, ADR 0085) : `GRANT UPDATE (expires_at, download_terms) ON app.publication TO app_rw` (colonnes seulement ; `state` et `ended_at` restent réservées à la fin de vie) et valeur `UPDATED` ajoutée à `ck_publication_history_event`. Le `PATCH` modifie ensemble `publication` et `publication_request` (`expires_at`, `download_terms`, `include_future_pages`). Migration `e12_1c2_private_pub_options`. Réversible : le `downgrade` remet l'ancien `ck_publication_history_event` en `NOT VALID` (les lignes `UPDATED` déjà écrites sont conservées, l'historique étant en ajout seul ; les nouvelles lignes sont contrôlées selon l'ancien catalogue) et retire le droit ; aucune ligne n'est supprimée. Côté public, le publisher met à jour `pub.publication` (`expires_at`, `download_terms`, `updated_at`) ; `pub.oai_record.datestamp` ne change pas. Détails de `UPDATED` : `{ <champ>: { "from", "to" } }`.

Implémentation (E11.3a, migration `e11_3a_private_repr_block`, ADR 0071) : colonne `public_representation.block_id uuid NULL`, clé étrangère composite `fk_public_representation_block` `(block_id, organization_id)` vers `block`, index partiel `ix_public_representation_block` (`WHERE block_id IS NOT NULL`). Elle rattache à leur bloc les médias servis à part (miniature et version légère d'une image, PDF d'un bloc nettoyé, ADR 0069, 0070) ; NULL pour les fichiers de la page entière. H-23 a ainsi toutes les clés pour supprimer une copie. Aucun droit nouveau : `app_rw` insère déjà des lignes entières et ne met jamais à jour cette colonne.

Usage (E11.3b2, ADR 0072) : les écritures privées sont dans `publication/publisher/repositories/private_writes.py`, en `app_rw` dans le `UnitOfWork` de l'organisation (RLS). `insert_publication` écrit `publication` (`state` `published`, `public_slug` = slug du document), `publication_page` (`included_block_ids` vide = page entière, `public_sha256` = empreinte de la copie publique de la page), `public_representation` (un id UUIDv7 par fichier, `block_id` pour les médias d'un bloc, `cleaning_policy_version`) et une ligne `publication_history` `PUBLISHED` (acteur NULL, `details` : compteurs seulement, DB-17). L'heure vient de `core.clock`. `existing_publication` relit la publication d'une demande et ses pages par page source, pour reprendre leurs identifiants au rejeu.

---

## 13. Base privée — socle : journal, outbox, idempotence, intégrité, notifications

### 13.1 Journal chaîné (R20, INV-6)

```sql
CREATE TABLE app.audit_log (
  id                 uuid PRIMARY KEY,
  chain_id           text NOT NULL,          -- 'org:<uuid>' ou 'platform'
  seq                bigint NOT NULL CHECK (seq >= 1),
  occurred_at        timestamptz NOT NULL,
  organization_id    uuid REFERENCES app.organization(id),
  actor_id           uuid REFERENCES app.app_user(id),
  actor_role         text,
  actor_system       text,                   -- 'system:publisher', ... (DB-19)
  operation          text NOT NULL,          -- catalogue DOMAIN_MODEL §12
  object_type        text NOT NULL,
  object_id          uuid,
  details            jsonb NOT NULL DEFAULT '{}'::jsonb,   -- jamais de contenu documentaire
  prev_hash          char(64) NOT NULL,      -- '0' × 64 pour la première entrée
  entry_hash         char(64) NOT NULL,
  CONSTRAINT uq_audit_chain_seq UNIQUE (chain_id, seq),
  CONSTRAINT ck_audit_chain_org CHECK ((chain_id = 'platform') = (organization_id IS NULL)),
  CONSTRAINT ck_audit_actor CHECK (actor_id IS NOT NULL OR actor_system IS NOT NULL)
);
CREATE INDEX ix_audit_org_time   ON app.audit_log (organization_id, occurred_at);
CREATE INDEX ix_audit_org_object ON app.audit_log (organization_id, object_type, object_id);
REVOKE UPDATE, DELETE, TRUNCATE ON app.audit_log FROM PUBLIC, app_rw;
```

Mise en œuvre (migration `20261203_E2_1_audit_log`, E2.1a) : contraintes de forme ajoutées au DDL ci-dessus (`ck_audit_seq`, `ck_audit_chain_id` : `chain_id` vaut `platform` ou `org:<organization_id>` ; `ck_audit_actor_system` : `system:<nom>` ; `ck_audit_operation` : code en majuscules ; `ck_audit_object_type` : `snake_case` ; `ck_audit_details` : objet JSON ; `ck_audit_prev_hash`, `ck_audit_entry_hash` : 64 caractères hexadécimaux minuscules ; `ck_audit_first_entry` : `prev_hash` nul si et seulement si `seq = 1`), index `ix_audit_log_actor_id` (clé étrangère). `app_rw` : `SELECT`, `INSERT` seulement. Triggers `trg_a_append_only` (BEFORE UPDATE OR DELETE, par ligne) et `trg_a_append_only_truncate` (BEFORE TRUNCATE) sur la fonction partagée `app.refuse_append_only()` (message `append_only`), qui s'appliquent aussi au propriétaire `app_owner`. La politique RLS `audit_tenant` de §4.4 est écrite en deux politiques équivalentes.

Calcul (dans `core.audit`, pas en SQL) : `entry_hash = SHA-256(prev_hash || canonical_json({seq, occurred_at, organization_id, actor_id, actor_role, actor_system, operation, object_type, object_id, details}))`, JSON canonique RFC 8785, dates ISO 8601 UTC en microsecondes. Insertion sous `pg_advisory_xact_lock(hashtext('audit:' || chain_id))`, `seq = dernier seq de la chaîne + 1`.

Précisions de mise en œuvre (`core.audit`, E2.1b) : `prev_hash` entre dans le calcul sous la forme de ses 64 caractères ASCII, suivis des octets du JSON canonique ; les identifiants sont des UUID en minuscules, les champs absents valent `null` ; `actor_role` = rôles du contexte de l'acteur, triés et séparés par une virgule (`author,visitor`), `NULL` pour un acteur système ; `occurred_at` est lu **après** le verrou, donc jamais décroissant dans une chaîne ; la chaîne est celle de la portée du `UnitOfWork` (organisation ou plateforme ; aucune chaîne dans le périmètre personnel H-25). `details` : clés en `snake_case`, aucune clé interdite par le filtre des journaux techniques (SEC-06), pas de nombre à virgule, entier dans l'intervalle sûr de RFC 8785, au plus 4 Kio canoniques.

Vérification (`core.audit`, E2.2a) : `verify_chain` (fonction pure) relit une chaîne dans l'ordre de `seq` et s'arrête à la première rupture, dont elle donne le `seq` et la cause : `seq_gap` (entrée manquante ; `seq` attendu), `prev_hash_mismatch` (l'entrée ne suit pas l'empreinte précédente, cas d'une entrée modifiée dont l'empreinte a été recalculée : rupture au `seq` suivant), `entry_hash_mismatch` (champs stockés différents des champs hachés). `AuditChainVerifier` lit une chaîne dans sa propre portée, par lots de 1 000 (curseur sur `seq`), avec `app_rw` : portée de l'organisation pour `org:<uuid>`, portée plateforme pour `platform` (§4.5, sans `BYPASSRLS`), sans prendre le verrou de la chaîne ; puis il inscrit `AUDIT_CHAIN_VERIFIED` (acteur `system:audit-verify`, `object_type = 'audit_log'`, `details` : `result` = `valid` | `broken`, `entries_checked`, `last_seq`, et `broken_seq`, `reason` en cas de rupture) dans une seconde transaction, dans la chaîne vérifiée, même rompue. Limite connue : la suppression des **dernières** entrées laisse une chaîne plus courte mais valide ; l'ancrage quotidien de la dernière empreinte (phase 2, H-17) la couvrira. Commande : `kimoko audit verify --org <slug> | --platform | --all` (code 0 si tout est valide, 1 si une chaîne est rompue, 2 pour une sélection invalide ou un slug inconnu).

Rapports de vérification (`audit_verification`, E2.2b, décision du 04/12/2026 : « rapport consultable » de `POST /audit:verify` = ressource dédiée) : une ligne par vérification d'une chaîne, propriété du module `admin` (le journal reste à `core.audit`).

```sql
CREATE TABLE app.audit_verification (
  id               uuid PRIMARY KEY,
  organization_id  uuid REFERENCES app.organization (id),       -- NULL : chaîne `platform`
  chain_id         text NOT NULL,                                -- 'org:<uuid>' | 'platform' (CHECK)
  kind             text NOT NULL CHECK (kind IN ('scheduled', 'on_demand')),
  requested_by     uuid REFERENCES app.app_user (id),            -- NOT NULL ssi on_demand
  requested_at     timestamptz NOT NULL,
  state            text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'completed')),
  completed_at     timestamptz,
  result           text CHECK (result IN ('valid', 'broken')),
  entries_checked  bigint, last_seq bigint,
  broken_seq       bigint, reason text                           -- ssi result = 'broken'
);
```

Contraintes `ck_audit_verification_*` (chaîne cohérente avec l'organisation, demandeur ssi `on_demand`, colonnes de résultat présentes ssi `completed`, `broken_seq`/`reason` ssi `broken`), index `ix_audit_verification_org_requested`, `ix_audit_verification_requested_by`. `app_rw` : `SELECT`, `INSERT`, `UPDATE` des seules colonnes de résultat, pas de `DELETE` ; `trg_audit_verification_final` refuse toute modification d'un rapport `completed` (`audit_verification_final`). RLS : `tenant_isolation` + `platform_chain` (comme `audit_log`). Le rapport est créé `pending` dans sa propre transaction, puis terminé dans la transaction qui relit la chaîne et inscrit `AUDIT_CHAIN_VERIFIED` (`details.verification_id` = identifiant du rapport) : rapport et entrée de journal sont validés ensemble. La tâche quotidienne `audit.verify_chain` crée des rapports `scheduled` ; la commande `kimoko audit verify` n'en crée pas (entrée de journal seule).

### 13.2 Outbox et événements traités

```sql
CREATE TABLE app.outbox_event (              -- sans RLS (DB-03) ; identifiants seulement
  id                 uuid PRIMARY KEY,       -- = event_id
  organization_id    uuid,
  event_type         text NOT NULL,          -- PageArchived, ...
  event_version      smallint NOT NULL DEFAULT 1,
  aggregate_type     text NOT NULL,
  aggregate_id       uuid NOT NULL,
  payload            jsonb NOT NULL,
  correlation_id     text,
  occurred_at        timestamptz NOT NULL DEFAULT now(),
  dispatched_at      timestamptz,
  attempts           integer NOT NULL DEFAULT 0,
  last_error         text                    -- sans contenu
);
CREATE INDEX ix_outbox_pending ON app.outbox_event (occurred_at) WHERE dispatched_at IS NULL;

CREATE TABLE app.processed_event (           -- ARCH-04 : idempotence des handlers
  event_id           uuid NOT NULL,
  handler_name       text NOT NULL,
  processed_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (event_id, handler_name)
);
```

Une notification `pg_notify('outbox', '')` est émise par un trigger `AFTER INSERT ... FOR EACH STATEMENT` sur `outbox_event` (réveil du dispatcher).

Mise en œuvre (migration `20261203_E2_3_outbox`, E2.3a) :

- **Acteur** : colonnes `actor_id uuid REFERENCES app.app_user(id)` et `actor_system text` ajoutées au DDL ci-dessus, avec `ck_outbox_event_actor` (l'un des deux) et `ck_outbox_event_actor_system` (`system:<nom>`), comme `audit_log`. L'acteur fait partie des champs communs de tout événement (`DOMAIN_MODEL.md` §11) et la ROADMAP (§2, E2) veut que l'outbox le porte ; le DDL de référence l'omettait.
- **Forme** : `ck_outbox_event_type` (PascalCase), `ck_outbox_event_version` (≥ 1), `ck_outbox_event_aggregate_type` (`snake_case`), `ck_outbox_event_payload` (objet JSON), `ck_outbox_event_correlation_id` (≤ 128), `ck_outbox_event_attempts` (≥ 0), `ck_outbox_event_last_error` (≤ 200 caractères : type d'erreur ou code, jamais de contenu) ; clés étrangères vers `organization` et `app_user` et leurs index ; `ix_outbox_dispatched` (partiel, pour la purge DB-21).
- **Droits** : `app_rw` a `SELECT`, `INSERT`, `DELETE`, et `UPDATE` sur les seules colonnes de suivi (`dispatched_at`, `attempts`, `last_error`) ; trigger `trg_outbox_keep_pending` (BEFORE DELETE, message `outbox_pending`) : un événement non distribué n'est jamais supprimé, seule la purge des événements distribués (E2.3b) supprime.
- **Réveil** : `trg_outbox_notify` appelle `app.notify_outbox()` ; la notification n'est délivrée qu'au COMMIT, une seule par transaction.
- `processed_event` : `ck_processed_event_handler_name` (`<module>.<nom>`), `ix_processed_event_processed_at` (purge), `app_rw` : `SELECT`, `INSERT`, `DELETE` ; pas de clé étrangère vers `outbox_event` (purges indépendantes ; en phase 4, les événements peuvent venir d'un bus).
- Les deux tables sont globales sans RLS (§4.3, DB-03) ; `outbox_event` porte `organization_id` sans politique, par décision : `tests/fixtures/tenants.py` (`UNSCOPED_TABLES`) l'écarte du test RLS généralisé.
- **File de tâches** (migration `20261203_E2_3b_procrastinate`, E2.3b) : le schéma `procrastinate` reçoit les objets de Procrastinate 3.12.0 depuis une copie versionnée (`backend/migrations/private/sql/procrastinate-3.12.0-schema.sql`, comparée à la bibliothèque installée par `tests/unit/core/test_jobs.py` : une montée de version de Procrastinate exige une migration qui applique ses propres scripts) ; chaque fonction reçoit `SET search_path = procrastinate, pg_catalog` (le dispatcher les appelle depuis une session `app_rw` dont le chemin ne contient pas ce schéma) ; `app_rw` : `SELECT`, `INSERT`, `UPDATE`, `DELETE` sur les tables, `USAGE` sur les séquences, `EXECUTE` sur les fonctions ; rien pour `PUBLIC` ; pas de RLS (identifiants seulement, comme DB-03). La connexion Procrastinate des workers fixe `search_path=procrastinate`.
- Distribution : `core.dispatcher` (E2.3b, `ARCHITECTURE.md` §9.2).
- Écriture : `core.events.Outbox.add(uow, actor, event)`, dans la transaction du `UnitOfWork` (organisation ou plateforme, jamais le périmètre personnel) ; `organization_id` = portée de la transaction, `correlation_id` = identifiant de la requête ou de la tâche courante, `occurred_at` = `core.clock`. La charge utile suit les règles de `details` du journal (clés `snake_case`, aucune clé interdite par SEC-06, pas de nombre à virgule), dans la limite de 64 Kio.

### 13.3 Idempotence des requêtes

```sql
CREATE TABLE app.idempotency_key (
  user_id            uuid NOT NULL,
  key                text NOT NULL CHECK (length(key) BETWEEN 8 AND 128),
  organization_id    uuid,
  method_path        text NOT NULL,          -- 'POST /api/v1/pages/{id}/archive'
  request_hash       char(64) NOT NULL,
  response_status    integer NOT NULL,
  response_body      jsonb NOT NULL,
  response_headers   jsonb NOT NULL DEFAULT '{}'::jsonb,   -- E2.5 : en-têtes rejoués (`Location`, `ETag` depuis E4.2)
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, key)
);
CREATE INDEX ix_idempotency_created ON app.idempotency_key (created_at);   -- purge > 7 jours
```

Implémentation (E2.5a, migration `e2_5_private_idempotency_key`) : contraintes nommées `pk_idempotency_key`, `fk_idempotency_key_user_id`, `ck_idempotency_key_length`, `ck_idempotency_key_hash`, `ck_idempotency_key_status` (2xx seulement), `ck_idempotency_key_headers` ; index `ix_idempotency_key_created_at`. Table globale (pas de `tenant_isolation`, §4.3) mais RLS `ENABLE` + `FORCE` : `own_idempotency_key` (`SELECT`) et `own_idempotency_key_insert` (`INSERT`) limitent à `user_id = app.current_app_user()` ; `expired_idempotency_key` (`SELECT`) et `expired_idempotency_key_delete` (`DELETE`) ne laissent voir et supprimer que les clés de plus de 7 jours, en contexte de plateforme sans utilisateur (la purge `core.purge_idempotency_keys`). `GRANT SELECT, INSERT, DELETE` à `app_rw`, pas d'`UPDATE` : une réponse stockée ne change jamais.

### 13.4 Intégrité des fichiers

```sql
CREATE TABLE app.fixity_check (              -- ajout seul (dossier §8.3)
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  file_object_id     uuid NOT NULL REFERENCES app.file_object(id),
  copy_location      text NOT NULL CHECK (copy_location IN ('primary', 'replica', 'offsite')),
  checked_at         timestamptz NOT NULL DEFAULT now(),
  outcome            text NOT NULL CHECK (outcome IN ('ok', 'mismatch', 'missing', 'unreadable', 'error')),
  observed_sha256    char(64)
);
CREATE INDEX ix_fixity_file_last ON app.fixity_check (organization_id, file_object_id, checked_at DESC);
CREATE INDEX ix_fixity_failures  ON app.fixity_check (organization_id, checked_at) WHERE outcome <> 'ok';
```

Implémentation (E3.6, migration `e3_6_private_fixity_check`) : contraintes nommées `pk_fixity_check`, `fk_fixity_check_organization_id`, `fk_fixity_check_file_object_id`, `ck_fixity_check_copy`, `ck_fixity_check_outcome`, `ck_fixity_check_observed` ; index supplémentaire `ix_fixity_check_file_object_id` (clé étrangère). RLS `tenant_isolation` (`ENABLE` + `FORCE`), `GRANT SELECT, INSERT` à `app_rw`, triggers `trg_a_append_only` et `trg_a_append_only_truncate` (`app.refuse_append_only()`, propriétaire compris). `outcome = 'error'` (magasin ou service de clés injoignable) est enregistré mais n'est ni un succès ni une alerte sur l'objet ; `FixityFailed` n'est émis que pour `mismatch`, `missing`, `unreadable`.

Objectif : chaque objet `archive` vérifié sur chaque copie au moins une fois tous les 30 jours (requête de sélection : objets dont la dernière vérification est la plus ancienne).

### 13.5 Notifications internes

```sql
CREATE TABLE app.notification (              -- DB-20 : notifications dans l'application
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES app.organization(id),
  user_id            uuid NOT NULL REFERENCES app.app_user(id),
  kind               text NOT NULL,          -- 'publication_needs_correction', 'import_ready', 'withdrawal_approval_needed', ...
  object_type        text NOT NULL,
  object_id          uuid NOT NULL,
  params             jsonb NOT NULL DEFAULT '{}'::jsonb,    -- clés i18n, identifiants ; pas de contenu
  created_at         timestamptz NOT NULL DEFAULT now(),
  read_at            timestamptz
);
CREATE INDEX ix_notification_user_unread ON app.notification (organization_id, user_id, created_at)
  WHERE read_at IS NULL;
```

Mise en œuvre (migration `20261204_E2_6_notification`, E2.6a) :

- Ajouts au DDL : contraintes nommées (`fk_notification_organization_id`, `fk_notification_user_id`), `ck_notification_kind` et `ck_notification_object_type` (codes `snake_case`), `ck_notification_params` (objet JSON), `ck_notification_read_at` (`read_at ≥ created_at`), index `ix_notification_user_created` (liste lue ou non, `created_at DESC, id DESC`) et `ix_notification_read_at` (purge).
- RLS : `tenant_isolation`, plus deux politiques **restrictives** `notification_recipient` (SELECT) et `notification_recipient_update` (UPDATE) : `user_id = app.current_app_user() OR app.current_app_user() IS NULL`. Un membre ne voit et ne marque que ses propres notifications ; une transaction sans utilisateur (worker, acteur `system:*`) voit celles de son organisation (envoi des e-mails, purge). L'insertion reste ouverte dans l'organisation : un producteur notifie quelqu'un d'autre.
- Droits : `SELECT, INSERT, DELETE` et `UPDATE (read_at)` seulement. `trg_notification_read_once` (message `notification_already_read` ou `notification_unread`) : `read_at` passe une seule fois de `NULL` à une date. `trg_notification_purge_only` (message `notification_not_expired`) : seules les notifications lues depuis plus de 180 jours se suppriment.
- Écriture : `core.notifications.Notifier.notify(uow, actor, recipient, kind, object_type, object_id, params)` dans la transaction de l'opération qui notifie (comme l'outbox), en contexte d'organisation ; le type est déclaré par le module producteur (`notification_kind("…")`) ; `params` est contrôlé comme les détails du journal (clés `snake_case`, aucune clé interdite par SEC-06, 2 Kio au plus).
- Copie par e-mail (E2.6b, 🟡 H-31, ADR 0020) : `notify` écrit aussi l'événement `NotificationCreated` dans l'outbox ; le handler `identity.on_notification_created` (`worker-default`, seul à joindre le relais SMTP, DEP-06) relit la notification, lit le paramètre d'organisation `notifications.email.<type>` (à défaut, le défaut déclaré par le type) et écrit au destinataire s'il est encore membre actif et que son compte n'est pas désactivé. L'e-mail ne contient que le titre du type dans la langue du membre et un lien vers l'application, jamais les `params` ni l'objet. Livraison « au moins une fois » : l'envoi a lieu juste avant la validation de la transaction du handler. Aucune colonne n'est ajoutée.

### 13.6 Purges autorisées

Seules ces suppressions physiques existent dans la base privée, toutes par tâches planifiées :

| Table | Règle |
|---|---|
| `idempotency_key` | Plus de 7 jours ; `core.purge_idempotency_keys` (01:15) |
| `processed_event` | Plus de 90 jours (l'outbox correspondante est dispatchée) ; `core.purge_processed_events` |
| `notification` | Lues depuis plus de 180 jours ; `identity.cleanup_notifications` (01:05), organisation par organisation |
| `outbox_event` | Dispatchés depuis plus de 90 jours 🔷 DB-21 (avec `UPDATE` interdit hors colonnes de suivi, et `DELETE` réservé à cette purge) ; `core.purge_outbox` |
| `page`, `block`, `block_source` | **Brouillons seulement**, à la demande de l'utilisateur (trigger) |
| `upload` | Expirés et non complétés, après 7 jours |

Hors schéma `app` : les workers suppriment les jobs Procrastinate **réussis** (`procrastinate.procrastinate_jobs`, schéma géré par la file de tâches) ; les jobs en échec sont conservés.

Aucune autre suppression. En particulier jamais sur `audit_log`, `page_seal`, `status_change`, `publication_history`, `fixity_check`, ni sur une page non `draft`.

RLS : `audit_log` (§4.4), `fixity_check`, `notification`, `upload`.

---

## 14. Triggers

Écrits en PL/pgSQL dans les migrations, `SECURITY INVOKER`, avec des messages d'erreur sous forme de **code stable** (`RAISE EXCEPTION USING ERRCODE = 'P0001', MESSAGE = '<code>'`) que `core.errors` traduit en code métier (`page_sealed` → `PAGE_SEALED`).

| Trigger | Table, moment | Règle | Message | Invariant |
|---|---|---|---|---|
| `trg_page_immutable` | `page` BEFORE UPDATE, DELETE | Si `OLD.state <> 'draft'` : `DELETE` interdit ; `UPDATE` autorisé **uniquement** pour `state: archived → withdrawn` (+ `updated_at`). Toute autre modification → exception. Si `OLD.state = 'draft'` et `NEW.state = 'archived'` : autorisé (archivage) à condition que `number = document.next_page_number - 1` (le service incrémente le compteur du document **avant** de mettre à jour la page, dans la même transaction) 🔷 DB-22. | `page_sealed` | INV-1, INV-2 |
| `trg_page_withdrawn_approved` | `page` BEFORE UPDATE OF `state` | `archived → withdrawn` seulement avec une demande `page_withdrawal` de la page, approuvée deux fois et non annulée (E12.4b, ADR 0089). | `withdrawal_not_approved` | INV-1, H-02 |
| `trg_page_insert_position` | `page` BEFORE INSERT | `state` doit être `draft` ; document non scellé ; `number` NULL. | `document_sealed`, `page_insert_invalid` | INV-10, R7 |
| `trg_page_erratum_target` | `page` BEFORE INSERT, UPDATE OF `corrects_page_id` | La page corrigée existe, est `archived` et appartient au même document. | `erratum_target_invalid` | DOM-03 |
| `trg_document_state` | `page` AFTER INSERT, UPDATE OF `state`, DELETE | Recalcule `document.state` : `sealed` si scellé ; sinon `archived` si ≥ 1 page `archived`/`withdrawn` ; sinon `in_construction`. | — | R8 |
| `trg_document_sealed` (réalisé : `trg_a_document_sealed`, E8.1) | `document` BEFORE UPDATE | Si `OLD.sealed_at IS NOT NULL` : seules `updated_at` et `internal_visibility` peuvent changer 🔷 DB-23. Passage à scellé : aucune page `draft` et au moins une page archivée. | `document_sealed`, `draft_pages_remain`, `no_archived_page` | INV-10, DOM-06 |
| `trg_document_slug_stable` | `document` BEFORE UPDATE OF `slug` | Refus si une page `archived`/`withdrawn` existe. | `slug_frozen` | DOM-01 |
| `trg_document_next_number` | `document` BEFORE UPDATE OF `next_page_number` | Le compteur ne peut qu'augmenter de 1 à la fois. | `page_number_invalid` | INV-2 |
| `trg_document_continuation_org` | `document` BEFORE INSERT, UPDATE OF `continues_document_id` | Document cible de la même organisation ; à la modification d'un lien non nul, parcours récursif de la chaîne depuis la cible (toute l'organisation, sans filtre de droits) sous `pg_advisory_xact_lock` par organisation : refus si elle retombe sur le document (E8.4, ADR 0053). | `continuation_invalid`, `continuation_cycle` | DOM-02 |
| `trg_block_immutable` | `block` BEFORE INSERT, UPDATE, DELETE | Interdit si la page n'est pas `draft`, **sauf** `UPDATE` limité à `status`, `validation_level`, `validated_by`, `validated_at`, `updated_at` ; et, **seule exception à INV-1, limitée à l'effacement légal** (E12.4c, option 2, décision de Gael du 28/12/2026, ADR 0091) : sur une page `withdrawn` dont la clé est effacée (`page_key.wrapped_dek IS NULL`), `UPDATE` qui met `text_plain` et `caption` à NULL et `text_content` au document vide `{"type": "doc", "content": []}`, aucune autre colonne ne changeant. | `page_sealed` | INV-1, H-02 |
| `trg_block_file_clean` | `block` BEFORE INSERT, UPDATE OF `file_id` | Le fichier est `clean`, de la même organisation. | `file_not_clean` | — |
| `trg_block_touch_page` | `block` AFTER INSERT, UPDATE, DELETE | Touche `page.updated_at` : l'`ETag` d'une page inclut ses blocs. | — | API-03 |
| `trg_block_source_immutable` | `block_source` BEFORE INSERT, UPDATE, DELETE | Interdit si la page du bloc n'est pas `draft` (H-22). | `page_sealed` | INV-1 |
| `trg_documented_fact_requires_source` | `block` contrainte différée (`CONSTRAINT TRIGGER ... DEFERRABLE INITIALLY DEFERRED`) AFTER INSERT, UPDATE | Si `origin IN ('ai','human_ai')` et `status = 'documented_fact'` : au moins une `block_source` dont `source.archived_page_id` pointe vers une page `archived`. | `documented_fact_requires_archived_source` | INV-7 |
| `trg_source_archived_page` | `source` BEFORE INSERT, UPDATE OF `archived_page_id` | La page référencée est `archived` (même organisation, par RLS). | `source_page_not_archived` | INV-7 |
| `trg_consent_immutable` | `consent` BEFORE UPDATE, DELETE | `DELETE` seulement si les pages concernées sont `draft` (ADR 0026) ; `UPDATE` limité à `revoked_at`, `revoked_by` (une seule fois). | `consent_immutable` | — |
| `trg_page_seal_consistency` | `page_seal` BEFORE INSERT | `manifest_sha256 = page.sealed_hash` ; page `archived`. | `seal_mismatch` | INV-1 |
| `trg_a_append_only` (+ `trg_a_append_only_truncate`) | `audit_log`, `page_seal`, `status_change`, `publication_history`, `fixity_check` BEFORE UPDATE, DELETE (et BEFORE TRUNCATE) | Exception par la fonction partagée `app.refuse_append_only()`, propriétaire compris (double garantie avec `REVOKE`). | `append_only` | INV-6 |
| `trg_page_key_shred_once` | `page_key` BEFORE UPDATE | Seule transition : `wrapped_dek` non NULL → NULL ; jamais l'inverse ; `kek_ref` immuable. | `page_key_immutable` | H-02 |
| `trg_page_key_shred_allowed` | `page_key` AFTER UPDATE OF `wrapped_dek` | L'effacement n'est permis que pour une page `withdrawn` dont une demande exécutée porte `crypto_shred` (E12.4c, ADR 0091). | `page_key_shred_refused` | H-02, DB-15 |
| `trg_page_text_erasure`, `trg_block_derivative_erasure` | `page_text`, `block_derivative` BEFORE DELETE | Suppression permise seulement pour une page `withdrawn` dont la clé est effacée (décision A, E12.4c). | `derived_erasure_refused` | H-02, H-20 |
| (`trg_a_block_immutable`, nouvelle version) | `block` BEFORE UPDATE | Vidage du texte saisi des blocs d'une page `withdrawn` à clé effacée (option 2, E12.4c, ADR 0091) ; le scellé (`page_seal`, `sealed_hash`, manifeste) n'est jamais touché. `app_rw` avait déjà `UPDATE` sur `block`. | `page_sealed` | INV-1, H-02 |
| `trg_publication_scope_archived` | `publication_scope_item` BEFORE INSERT | Une cible `page` est `archived` ; une cible `block` appartient à une page `archived`. | `scope_not_archived` | INV-3 |
| `trg_publication_page_number` | `publication_page` BEFORE INSERT | `public_number = page.number` de la page source ; page source `archived` et du document de la publication (E11.2a, ADR 0067). | `public_number_mismatch` | R6 |
| `trg_check_result_immutable` | `publication_check_result` BEFORE UPDATE | Seules les colonnes de décision humaine peuvent être renseignées, une fois, sur un `uncertain`. | `check_result_immutable` | INV-11 |
| `trg_status_change_logged` | — | (pas de trigger : l'insertion dans `status_change` est faite par le service, testée) | — | R19 |

Implémentation (E5.5, migration `e5_5_private_immutability`) : `trg_a_page_immutable`, `trg_a_block_immutable` et `trg_a_block_source_immutable` portent le préfixe `trg_a_` de E4 (ils s'exécutent avant `trg_z_touch_updated_at`) ; `trg_document_state` est livré tel quel. Précisions : `trg_a_page_immutable` accepte `draft → archived` (numéro = `next_page_number - 1`, sinon `page_number_invalid` ; `id`, `organization_id`, `document_id`, `created_*` inchangés) et `archived → withdrawn` (seuls `state` et `updated_at` changent) ; `withdrawn` est terminal. `trg_a_block_immutable` compare `to_jsonb(NEW)` et `to_jsonb(OLD)` privés des colonnes `status`, `validation_level`, `validated_by`, `validated_at`, `updated_at` ; un bloc ne peut ni quitter une page archivée ni y entrer. INV-7 (ADR 0030) : `trg_documented_fact_requires_source` sur `block`, `trg_block_source_documented_fact` sur `block_source` et `trg_source_documented_fact` sur `source` (`UPDATE OF archived_page_id`) sont des contraintes différées qui partagent `app.check_documented_fact_source()` ; seule une page `archived` compte comme source. **Non couvert (E12)** : le retrait H-02 d'une page qui est la seule source d'un fait documenté d'origine IA. Les triggers de E4 ne changent pas (`touch_*` ne touchent déjà que les brouillons). E12.4c (migration `e12_4c_private_crypto_shred`, ADR 0091) remplace le corps de `app.check_block_immutable` pour y ajouter la branche de l'effacement légal (voir le tableau) ; le downgrade remet le corps E5.5.
| `trg_outbox_notify` | `outbox_event` AFTER INSERT FOR EACH STATEMENT | `pg_notify('outbox', '')`. | — | — |
| `trg_touch_updated_at` | tables avec `updated_at` BEFORE UPDATE | `updated_at = now()` (sauf si la ligne est bloquée par un trigger d'immutabilité, qui s'exécute avant). | — | — |

Ordre d'exécution : PostgreSQL exécute les triggers d'un même moment par **ordre alphabétique** ; les triggers d'immutabilité sont donc préfixés pour passer en premier (`trg_a_page_immutable`, …) 🔷 DB-24, et `trg_touch_updated_at` est nommé `trg_z_touch_updated_at`.

Chaque trigger a un test dans `tests/invariants/` (via SQL direct avec `app_rw`) — voir §22.

---

## 15. Vues

### 15.1 Prêt à publier (INV-11)

```sql
CREATE VIEW app.v_publication_run_ready AS
SELECT r.id AS run_id, r.organization_id, r.request_id, r.page_id,
       bool_and(
         res.outcome = 'passed'
         OR (res.outcome = 'uncertain' AND res.overridden_by IS NOT NULL)
       ) FILTER (WHERE res.severity = 'blocking') AS ready,
       bool_or(p.rejects_definitively AND res.outcome <> 'passed') AS rejected
FROM app.publication_check_run r
JOIN app.publication_check_result res ON res.run_id = r.id
JOIN app.publication_policy p ON p.id = res.policy_id
GROUP BY r.id, r.organization_id, r.request_id, r.page_id;
```

La vue s'appuie sur la RLS des tables sous-jacentes (`security_invoker = true`). Une campagne sans résultat pour une règle bloquante active est **incomplète**, donc non prête : le service vérifie aussi que **toutes** les règles bloquantes actives ont un résultat (test dédié).

### 15.2 Erratum (renvoi calculé)

```sql
CREATE VIEW app.v_page_errata AS
SELECT corrected.id AS page_id, erratum.id AS erratum_page_id, erratum.number AS erratum_number
FROM app.page corrected
JOIN app.page erratum ON erratum.corrects_page_id = corrected.id AND erratum.state = 'archived';
```

Réalisation (E8.2, migration `e8_2_private_page_errata`) : vue créée `WITH (security_invoker = true)`, pour que la RLS de `page` s'applique au lecteur ; `app_rw` n'a que `SELECT`. Un erratum en construction n'y figure jamais (INV-9). La lecture passe d'abord par la page corrigée, lue sous `document.read` ; l'erratum est du même document (DOM-03).

### 15.3 Supervision de plateforme (sans contenu)

Fonctions `SECURITY DEFINER` appartenant à `app_owner`, avec `search_path` figé, qui ne renvoient **que des agrégats** par organisation (nombre de contrôles `failed`/`uncertain` sur 30 jours, signalements ouverts, échecs d'intégrité, pages archivées, utilisateurs actifs) — jamais d'identifiant de document, de titre ni de texte :

| Fonction | Usage |
|---|---|
| `app.platform_anomalies(since timestamptz)` | `central_supervisor` |
| `app.platform_pilot_metrics()` | Tableaux de bord (critères du pilote) |
| `app.platform_publication_locate(target uuid)` | `platform_operator` : organisation et état d'une publication en vigueur (E13.5c) |
| `app.platform_publication_find(org_slug text, slug text)` | `platform_operator` : la publication en vigueur d'un slug public (E13.5c) |

`EXECUTE` accordé à `app_rw` ; le service n'appelle ces fonctions que dans le contexte de plateforme (DB-04). Ce sont les **seuls** objets `SECURITY DEFINER` autorisés 🔷 DB-25.

Réalisation (E13.5b, migration `e13_5b_private_platform_superv`, ADR 0094) : plpgsql, propriétaire `app_owner`, `SET search_path = pg_catalog, pg_temp`, `REVOKE ALL … FROM PUBLIC`, `EXECUTE` à `app_rw` seul. Refus `42501 PLATFORM_SCOPE_REQUIRED` hors `app.platform_scope = 'on'`. Pour chaque organisation, la fonction quitte la portée de plateforme, fixe `app.current_org_id` et compte sous les politiques `tenant_isolation` existantes (aucune nouvelle politique, aucun `BYPASSRLS`), puis rend `platform_scope = 'on'` et `current_org_id = ''` avant de rendre la main. Colonnes : `organization_id` et des `bigint` seulement — `platform_anomalies` : `checks_failed`, `checks_uncertain` (résultats des exécutions de contrôle commencées depuis `since`), `reports_open` (signalements non traités), `fixity_failures` (contrôles d'intégrité en échec depuis `since`) ; `platform_pilot_metrics` : `archived_pages`, `active_members` (adhésions non révoquées de comptes non désactivés). Le test DB-25 (`test_migrations.py`) vérifie la liste exacte de ces fonctions, leur propriétaire, leur `search_path` et leurs droits.

Réalisation (E13.5c, migration `e13_5c_private_platform_moder`, ADR 0095) : `platform_publication_locate` et `platform_publication_find`, mêmes garanties (propriétaire, `search_path`, droits, refus hors portée de plateforme, portée rendue avant de rendre la main). `locate` parcourt les organisations et s'arrête à la première qui porte la publication ; `find` ne fixe que l'organisation du slug. Sortie : `publication_id`, `organization_id`, `state` (`app.publication_state`), pour une publication `published` ou `suspended` seulement ; jamais de document, de titre ni de texte. Elles ne font que localiser : l'écriture de modération passe par le service, en portée de l'organisation.

---

## 16. Base publique `kimoko_public`

Elle ne contient **que** ce qui est publié et est **reconstructible** intégralement depuis la base privée (`kimoko publisher rebuild`). Aucune clé étrangère vers la base privée (bases distinctes) ; les identifiants publics sont ceux des objets de publication, **jamais** ceux des pages privées.

Implémentation (E11.1, migration `e11_1_public_tables`, ADR 0066) : toutes les tables ci-dessous sauf `pub.incoming_report`, créée en E12. Pas de RLS sur `pub` (données publiques, `public_reader` en lecture seule). Clés étrangères sans `ON DELETE CASCADE` : le publisher supprime les enfants avant les parents. Pas de `CHECK` sur les valeurs d'enum.

Implémentation (E11.3a, ADR 0071) : les écritures du publisher sont dans `publication/publisher/repositories/public_zone.py`. `write_publication` remplace exactement l'état public d'une publication dans une transaction : upsert de l'organisation, de la publication, des pages, des entrées de recherche et de la notice OAI ; pages absentes du nouveau contenu supprimées (entrée de recherche, blocs, puis page) ; blocs d'une page supprimés puis réécrits avec de nouveaux UUIDv7, jamais l'identifiant d'un bloc privé ; `title_cache` = titre de la page, sinon titre de la publication. `withdraw_publication` applique la règle de retrait H-23 ci-dessous (avec `public_page_count = 0`). `updated_at` et `datestamp` viennent de `core.clock`.

E11.3c (ADR 0073) : `publisher rebuild` relit les lignes privées enregistrées (`publisher/repositories/recorded.py`) et ne réécrit une publication que si les clés et empreintes refaites sont identiques à `public_representation` et `publication_page.public_sha256` (sinon `mismatch`, rien d'écrit). Les publications `pub` actives non `published` côté privé sont retirées (H-23) et les objets du bucket `public` non enregistrés sont supprimés. Les identifiants de `pub.block` sont réattribués à chaque écriture : la reproduction exacte les exclut.

E11.3b2 : `active_publication_by_slug` lit la publication active d'une organisation et d'un slug, avec ses pages par numéro (reprise des identifiants au rejeu, ADR 0072 décision 1).

```sql
CREATE SCHEMA pub;

CREATE TABLE pub.organization (
  id                 uuid PRIMARY KEY,       -- = organization.id
  slug               text NOT NULL,
  name               text NOT NULL,
  presentation       jsonb NOT NULL DEFAULT '{}'::jsonb,
  CONSTRAINT uq_pub_organization_slug UNIQUE (slug)
);

CREATE TABLE pub.publication (
  id                 uuid PRIMARY KEY,       -- = publication.id privé
  organization_id    uuid NOT NULL CONSTRAINT fk_pub_publication_organization_id REFERENCES pub.organization(id),
  slug               text NOT NULL,
  title              text NOT NULL,
  description        text,
  category           text,
  doc_type           text,
  language           text,
  document_date_start date,
  document_date_end  date,
  date_precision     text,
  published_at       timestamptz NOT NULL,
  expires_at         timestamptz,
  download_terms     text NOT NULL,
  license            text,
  public_page_count  integer NOT NULL,
  is_active          boolean NOT NULL DEFAULT true,
  updated_at         timestamptz NOT NULL DEFAULT now(),   -- fixé par le publisher (core.clock)
  CONSTRAINT ck_pub_publication_page_count CHECK (public_page_count >= 0)   -- ADR 0066
);
CREATE UNIQUE INDEX uq_pub_publication_active_slug ON pub.publication (organization_id, slug) WHERE is_active;

CREATE TABLE pub.page (
  id                 uuid PRIMARY KEY,       -- = publication_page.id (jamais page.id privé)
  publication_id     uuid NOT NULL CONSTRAINT fk_pub_page_publication_id REFERENCES pub.publication(id),
  number             integer NOT NULL,       -- numéro définitif (citation stable)
  title              text,
  page_date_start    date,
  page_date_end      date,
  date_precision     text,
  archived_at        timestamptz NOT NULL,
  citation           text NOT NULL,          -- « Mouyondzi, page 12, archivée le 23/11/2026 »
  public_identifier  text NOT NULL,          -- '{org_slug}/{doc_slug}/p/{numéro}' (H-18)
  is_partial         boolean NOT NULL,       -- « Extrait — blocs publiés »
  is_withdrawn_notice boolean NOT NULL DEFAULT false,   -- H-02 : seulement la mention
  withdrawn_notice   text,
  public_copy_key    text,
  light_copy_key     text,
  thumbnail_key      text,
  word_positions_key text,
  public_sha256      char(64),
  errata_page_number integer,                -- renvoi vers l'erratum publié
  corrects_page_number integer,
  CONSTRAINT uq_pub_page_number UNIQUE (publication_id, number),
  CONSTRAINT ck_pub_page_number CHECK (number > 0),                          -- ADR 0066
  CONSTRAINT ck_pub_page_sha256 CHECK (public_sha256 ~ '^[0-9a-f]{64}$'),    -- ADR 0066
  CONSTRAINT ck_pub_page_notice CHECK (NOT is_withdrawn_notice OR (withdrawn_notice IS NOT NULL
                                   AND public_copy_key IS NULL AND light_copy_key IS NULL))
);

CREATE TABLE pub.block (
  id                 uuid PRIMARY KEY,
  page_id            uuid NOT NULL CONSTRAINT fk_pub_block_page_id REFERENCES pub.page(id),
  position           integer NOT NULL,
  type               text NOT NULL,
  text_html          text,                   -- HTML assaini
  media_key          text,
  caption            text,
  language           text,
  status             text NOT NULL,
  origin             text NOT NULL,
  validation_level   text NOT NULL,
  validated_by_name  text,
  validated_at       timestamptz,
  is_unsourced       boolean NOT NULL,       -- INV-8
  sources            jsonb NOT NULL DEFAULT '[]'::jsonb,         -- références publiques uniquement
  attribution_labels jsonb NOT NULL DEFAULT '[]'::jsonb,         -- Local Contexts
  CONSTRAINT uq_pub_block_position UNIQUE (page_id, position)
);

CREATE TABLE pub.search_entry (              -- index public distinct ✅
  page_id            uuid PRIMARY KEY CONSTRAINT fk_pub_search_entry_page_id REFERENCES pub.page(id),
  publication_id     uuid NOT NULL CONSTRAINT fk_pub_search_entry_publication_id REFERENCES pub.publication(id),
  organization_id    uuid NOT NULL CONSTRAINT fk_pub_search_entry_organization_id REFERENCES pub.organization(id),
  category           text,
  doc_type           text,
  page_date_start    date,
  title_cache        text,
  public_text        text NOT NULL,          -- OCR limité aux blocs publiés
  search_vector      tsvector GENERATED ALWAYS AS (
                       setweight(to_tsvector('pub.french_unaccent', coalesce(title_cache, '')), 'A') ||
                       setweight(to_tsvector('pub.french_unaccent', public_text), 'B')) STORED
);
CREATE INDEX ix_pub_search_fts  ON pub.search_entry USING gin (search_vector);
CREATE INDEX ix_pub_search_trgm ON pub.search_entry USING gin (public_text gin_trgm_ops);
CREATE INDEX ix_pub_search_filters ON pub.search_entry (organization_id, category, doc_type, page_date_start);
CREATE INDEX ix_pub_search_entry_publication_id ON pub.search_entry (publication_id);  -- retrait H-23, ADR 0066

CREATE TABLE pub.oai_record (                -- DB-26 : moissonnage OAI-PMH, y compris les suppressions
  identifier         text PRIMARY KEY,       -- 'oai:<domaine>:<org_slug>/<doc_slug>'
  publication_id     uuid NOT NULL,
  set_spec           text NOT NULL,          -- slug de l'organisation
  datestamp          timestamptz NOT NULL,
  is_deleted         boolean NOT NULL DEFAULT false,
  metadata_dc        jsonb,                  -- Dublin Core ; NULL si supprimé
  CONSTRAINT ck_pub_oai_record_deleted CHECK (is_deleted = (metadata_dc IS NULL))   -- ADR 0066
);                                           -- pas de clé étrangère : survit à sa publication
CREATE INDEX ix_pub_oai_datestamp ON pub.oai_record (set_spec, datestamp);

CREATE TABLE pub.incoming_report (           -- ARCH-07 : seule écriture depuis la zone publique (E12)
  id                 uuid PRIMARY KEY,       -- généré par public-api (UUIDv7)
  publication_id     uuid NOT NULL,
  public_page_number integer,
  reason             text NOT NULL CHECK (reason IN ('illegal', 'personal_data', 'rights', 'error', 'other')),
  message            text CHECK (length(message) <= 4000),
  reporter_contact   text CHECK (length(reporter_contact) <= 320),
  created_at         timestamptz NOT NULL DEFAULT now()
);
```

Règles :
- `public_reader` lit tout sauf `pub.incoming_report`, qu'il ne peut **qu'insérer**. `publisher_writer` le relève, crée `app.publication_report` (contact chiffré) puis **supprime** la ligne publique.
- Implémentation (E12.2a, migration `e12_2a_public_incoming_report`, ADR 0086) : DDL ci-dessus, plus `ck_pub_incoming_report_page` (numéro ≥ 1) et l'index `ix_pub_incoming_report_created_at (created_at, id)` (ordre de relève). Les privilèges par défaut d'E0.6 sont révoqués : `public_reader` n'a que `INSERT`, `publisher_writer` n'a que `SELECT` et `DELETE`. La relève (`publication.collect_incoming_reports`, toutes les 5 minutes) crée la ligne privée de même identifiant puis supprime la ligne publique.
- Lors d'un retrait ou d'une expiration (H-23) : `pub.publication.is_active = false`, suppression des `pub.search_entry`, `pub.page`, `pub.block` de la publication, `pub.oai_record.is_deleted = true`. Lors d'une suspension : même purge qu'un retrait (ADR 0084, qui remplace « `is_active = false` seulement »).
- Aucune donnée personnelle hors : nom du validateur (`validated_by_name`, choisi pour l'affichage public) et contact de signalement en transit.
- Toute écriture du publisher sur une publication se fait **dans une transaction** de la base publique ; elle est idempotente (`INSERT … ON CONFLICT (id) DO UPDATE`).

---

## 17. Recherche plein texte

Configuration identique dans les deux bases (schémas `app` et `pub`) :

```sql
CREATE TEXT SEARCH CONFIGURATION app.french_unaccent (COPY = pg_catalog.french);
ALTER TEXT SEARCH CONFIGURATION app.french_unaccent
  ALTER MAPPING FOR hword, hword_part, word WITH unaccent, french_stem;
-- idem pour pub.french_unaccent dans kimoko_public
```

| Recherche | Source | Méthode |
|---|---|---|
| Privée, pages archivées | `app.page_text.search_vector` (courant) | `websearch_to_tsquery('app.french_unaccent', :q)`, `ts_rank_cd` + bonus titre, `ts_headline` pour l'extrait |
| Privée, brouillons de l'utilisateur | `app.block.text_plain` | `pg_trgm` (`%`, `similarity`), limité aux brouillons visibles |
| Publique | `pub.search_entry.search_vector` | Même algorithme |

**Règle INV-4** : la condition de droits (`AccessPolicy.filter_query`) est une **jointure ou un prédicat de la même requête**, placée **avant** `ORDER BY`, `LIMIT` et tout `count`. Les compteurs exposés sont des estimations calculées dans la même requête filtrée.

Implémentation (E9.1, ADR 0054) : aucune migration. Une instruction à trois CTE (`hits`, `best`, page par curseur `(score, page_id)`) ; les droits sont les sous-requêtes `readable_document_ids` et `visible_draft_page_ids` de `documents` ; rang archivé = `ts_rank_cd(…, 32)` + 0,5 si le titre correspond (le titre seul ne suffit pas à trouver une page) ; brouillons par `word_similarity` (`<%`) sur `block.text_plain` ; pages `withdrawn` exclues ; `total_estimate` = pages correspondantes dans les droits. Pas de tâche `search.index_page` : `search_vector` est une colonne générée.

---

## 18. Données de référence et amorçage

### 18.1 Par migration (identiques dans tous les environnements)

| Table | Contenu |
|---|---|
| `role` | `visitor`, `author`, `guest_contributor`, `archivist`, `validator` (phase 2), `org_admin`, `central_supervisor`, `platform_operator`, avec libellés français et portée |
| `source_type` | `peer_reviewed` (Publication évaluée par des pairs), `institutional` (Document institutionnel), `book` (Ouvrage), `technical_report` (Rapport technique), `testimony` (Témoignage), `oral_source` (Source orale), `personal_document` (Document personnel) |
| `validation_transition_rule` | Valeurs DOM-08 de la phase 1 (`DOMAIN_MODEL.md` §6.6) ; les lignes `validator` sont ajoutées par la migration de la phase 2 |
| `publication_policy` (globales) | Les 14 règles de `DOMAIN_MODEL.md` §9.12, version 1, avec gravité, `rejects_definitively` (`security.antivirus`, `consent.sacred`) ; `privacy.signatures` (avertissement) créée **active**, son exécution renvoie `skipped` en phase 1 ; `consent.living_person_sheet` (bloquante) créée **inactive** jusqu'à la phase 2, car aucune fiche n'existe en phase 1 🔷 DB-27 |

Une donnée de référence ne se modifie que par une **nouvelle migration** (nouvelle version de règle plutôt que modification d'une version existante).

### 18.2 Par la commande `kimoko bootstrap`

Organisation principale (`is_main = true`) avec ses paramètres par défaut (`settings` vide : les défauts de `DOMAIN_MODEL.md` §14 s'appliquent quand une valeur est absente), premier `org_admin` (avec `visitor`, comme tout compte), premier `platform_operator`, entrée de journal de la chaîne `platform` (E2). Idempotente ; une adhésion révoquée du premier administrateur est réactivée.

### 18.3 Données de développement

`kimoko seed-dev` (environnement `dev` uniquement, refusé ailleurs) : deux organisations fictives, utilisateurs de chaque rôle, documents dans tous les états, publications, chaînes canari. Aucune donnée réelle.

**État réel (E11.8, ADR 0082)** : `seed-dev` crée seulement l'organisation canari (même logique que `kimoko bootstrap-canary`, acceptée en `dev` et `staging`). Le jeu complet décrit ci-dessus n'est pas réalisé et reste à planifier.

---

## 19. Tables réservées des phases 2 à 4

**Ne pas créer en phase 1.** Les noms sont réservés ; aucune table, colonne ni type ne doit les utiliser à un autre usage. Les définitions de conception figurent dans `docs/dossier-technique.md` §6.9–6.10 et seront reprises ici au démarrage de la phase concernée.

| Phase | Tables et types réservés |
|---|---|
| 2 — Recherche relationnelle, connaissances | `passage`, `passage_embedding` (pgvector, 1024 dimensions, index HNSW), `entity`, `entity_mention`, `entity_relation`, `relation_evidence`, `passage_relation`, `passage_relation_member`, `source_annotation` (H-22), `knowledge_validation`, `contestation`, `audit_anchor` (RFC 3161, H-17) ; types `relation_family`, `relation_kind`, `entity_kind` ; vue `entity_sheet` ; `pub.entity_sheet` |
| 2 — IA | `ai_trace`, `ai_quota_usage` |
| 2 — Immersion | `immersion`, `immersion_session`, `immersion_participant`, `immersion_configuration`, `immersion_theme`, `immersion_history`, `research_query`, `research_result`, `document_excerpt`, `excerpt_relation`, `excerpt_group`, `excerpt_ranking`, `research_source`, `immersion_question`, `immersion_response`, `dialogue_turn`, `knowledge_contribution`, `research_annotation` |
| 3 — Laboratoire d'idées | `research_idea`, `research_hypothesis`, `research_problem`, `experiment_proposal`, `research_conclusion`, `idea_relation`, `idea_vote` |
| 3 — Transmission, veille | `learning_path`, `learning_item`, `watch_topic`, `watch_alert`, `external_source_connector` (colonne `license NOT NULL`, H-04) |
| 3 — Identifiants pérennes | `persistent_identifier` (ARK/DOI, H-18) |
| 4 | `discovery_run`, `discovery_lead`, `decision_scenario` |

Vocabulaire fixé pour la phase 2 : une ligne de `immersion_participant` représente un **immergé** ; son rôle est un type `immersion_role` (`initiator`, `participant`, `researcher`, `mentor`, `validator`, `observer`) ; une piste s'appelle `lead` (voir `DOMAIN_MODEL.md` §2.5–2.6).

Règles de phase 2 déjà fixées (à respecter dès la conception de la phase 1) : `passage` ne référence que des pages `archived` (trigger) ; `passage_relation` exige une justification et `validated_by` pour `validated`/`rejected` ; toutes portent `organization_id` + RLS.

---

## 20. Migrations

### 20.1 Organisation

| Élément | Règle |
|---|---|
| Outil | Alembic, deux arbres : `backend/migrations/private/versions/` (`kimoko_private`) et `backend/migrations/public/versions/` (`kimoko_public`) ; `alembic -n private` / `-n public` (sections de `backend/alembic.ini`). Environnement commun `kimoko.core.migrations` : connexion `MIGRATION_DATABASE_*` (`app_owner`), la section choisit la base. Table `alembic_version` dans le schéma `public` de chaque base (le `downgrade base` peut ainsi supprimer `app` et `pub`). |
| Exécution | Conteneur `migrate` (rôle `app_owner`) avant le démarrage de l'API ; jamais par l'API elle-même |
| Granularité | Une migration par tâche du plan qui change le schéma ; nom : `<AAAAMMJJ>_<epic-tâche>_<objet>.py` (ex. `20261205_E5_4_page_seal.py`) |
| Contenu obligatoire | Tables, contraintes, index, **triggers**, **RLS** (`ENABLE` + `FORCE` + politique), **droits** (`GRANT`/`REVOKE`), données de référence |
| Autogénération | Point de départ seulement : toujours relire, compléter (triggers, RLS, droits, types ENUM) et nommer les contraintes |
| Réversibilité | `downgrade()` complet et testé en CI (`upgrade head` → `downgrade base` → `upgrade head`) ; exceptions (valeur d'ENUM ajoutée) documentées dans la migration et un ADR |
| Tables scellées | `page`, `block`, `block_source`, `page_seal`, `page_key`, `audit_log`, `status_change`, `publication_history`, `fixity_check` : **ajout de colonnes uniquement** (nullable ou avec défaut) ; jamais de `DROP COLUMN`, de changement de type destructeur, ni de `UPDATE` de masse sur des lignes archivées |
| Migrations de données | Interdites sur les lignes scellées. Sur les autres, en lot, par organisation (`SET LOCAL app.current_org_id`), car `app_owner` est soumis à la RLS (`FORCE`) |
| Verrous | Index créés `CONCURRENTLY` sur les grandes tables dès que la volumétrie le justifie (dans une migration séparée, non transactionnelle) |

### 20.2 Liste de contrôle d'une migration

- [ ] Noms conformes (§2) et contraintes nommées.
- [ ] `organization_id NOT NULL` + RLS `ENABLE`/`FORCE` + politique `tenant_isolation` pour toute table de contenu.
- [ ] `GRANT` explicites pour `app_rw` (§3.2), y compris par colonne ; aucun droit à `PUBLIC`.
- [ ] Triggers d'immutabilité ou d'ajout seul si la table l'exige.
- [ ] Index des clés étrangères utilisées en jointure et des filtres fréquents.
- [ ] `downgrade()` testé.
- [ ] Tests d'invariants et de RLS ajoutés ou mis à jour (§22).
- [ ] Ce document mis à jour si le schéma de référence change.

---

## 21. Requêtes et index : règles de performance

- **Toujours** filtrer par `organization_id` en tête de prédicat (même si la RLS l'impose) pour que les index composés `(organization_id, …)` servent.
- Pagination par **curseur** sur une clé triée (`(created_at, id)` ou `(number)`), jamais `OFFSET` sur de grandes tables.
- Pas de `SELECT *` dans les dépôts ; colonnes explicites.
- Réordonnancement des brouillons (index unique partiel sur `draft_position`) : dans une transaction, décaler d'abord les positions vers des valeurs négatives temporaires puis réaffecter, ou utiliser des positions espacées ; documenté dans le dépôt de `documents` 🔷 DB-10.
- Comptages : `count(*)` exact seulement sur des ensembles bornés (pages d'un document) ; ailleurs estimation filtrée.
- `page_text` : toujours filtrer `is_current` (index partiels).
- Archivage : `SELECT … FROM document WHERE id = :id FOR UPDATE` avant d'attribuer un numéro.
- Journal : verrou consultatif par chaîne ; ne jamais lire le journal entier dans une requête HTTP (pagination par `seq`).
- Cible pilote ×3 (30 000 pages, 150 utilisateurs) : recherche p95 < 500 ms, archivage d'une page (hors aperçu) < 3 s, liste des documents p95 < 200 ms.

---

## 22. Tests de la base

| Test | Emplacement | Vérifie |
|---|---|---|
| Un test par trigger d'immutabilité | `tests/invariants/` | Refus **en SQL direct** avec `app_rw` (et refus métier par l'API, test jumeau) |
| Isolation RLS | `tests/security/test_rls_tenant_tables.py` (généré depuis le catalogue), `test_rls_user_scope.py` ; `tests/invariants/test_inv_05_tenant_isolation.py` (SQL direct et API) | Avec `app.current_org_id = A`, **aucune** ligne de B dans **toutes** les tables à RLS (test généré à partir de la liste des tables portant `organization_id`) ; sans organisation fixée, aucune ligne |
| Couverture RLS | `tests/security/test_rls_coverage.py` | Toute table du schéma `app` qui a `organization_id` a `relrowsecurity` **et** `relforcerowsecurity` ; toute table sans RLS figure dans la liste §4.3 |
| Droits | `tests/security/test_grants.py` | `app_rw` n'a ni `UPDATE` ni `DELETE` sur les tables d'ajout seul ; `public_reader` n'a que `SELECT` (+ `INSERT` sur `incoming_report`) ; aucun rôle applicatif n'a `BYPASSRLS` ; aucun `SECURITY DEFINER` hors liste §15.3 |
| Séparation des bases | `tests/security/test_database_separation.py` | `app_rw` ne peut pas se connecter à `kimoko_public` ; `public_reader` et `publisher_writer` ne peuvent pas se connecter à `kimoko_private` |
| Chaîne d'audit | `tests/integration/core/test_audit_log.py`, `tests/integration/core/test_audit_chain.py` | 1 000 insertions concurrentes : pas de trou de `seq`, chaîne valide (E2.1b) ; altération (`app_owner`, trigger levé) détectée au bon `seq` (E2.2a) |
| Rapports de vérification | `tests/integration/admin/test_audit_verification.py` | Un rapport `scheduled` par chaîne, terminé avec son `AUDIT_CHAIN_VERIFIED` ; rupture rapportée sans arrêter les autres chaînes ; rapport terminé définitif pour `app_rw` ; lecture dans sa chaîne seulement (E2.2b) |
| Migrations | CI | `upgrade head` → `downgrade base` → `upgrade head` sur les deux bases |
| Canaris | `tests/security/` | Une chaîne canari d'un contenu privé n'apparaît dans **aucune** colonne de `kimoko_public` |
| Reconstruction | `tests/integration/publication/test_rebuild.py` | `publisher rebuild` reproduit exactement la base publique |

---

## 23. Ordre de création par epic

| Epic | Objets créés |
|---|---|
| E0 | Rôles, bases (scripts `infra/postgres/init`) ; puis migration `20261201_E0_6_foundation` dans chaque arbre : extensions (schéma `public`), schémas `app`, `procrastinate` (vide, rempli par Procrastinate) et `pub` avec les privilèges par défaut de §3.3, configurations FTS, fonctions `current_org()` / `current_app_user()` (`EXECUTE` à `app_rw` seul), fonction `app.touch_updated_at()` à attacher sous le nom `trg_z_touch_updated_at` (aide `kimoko.core.migrations.touch_updated_at_trigger`) |
| E1 | `organization`, `app_user`, `role` (+ données), `membership`, `membership_role`, `platform_role`, `processing_register` |
| E2 | `audit_log`, `outbox_event`, `processed_event`, objets du schéma `procrastinate`, `idempotency_key`, `notification`, triggers d'ajout seul et de notification |
| E3 | Types fichiers, `file_object`, `upload`, `fixity_check` |
| E4 | `document`, `document_member`, `page`, `block`, `source_type` (+ données), `source`, `block_source`, `status_change`, `validation_transition_rule` (+ données), `consent`, triggers de documents et de brouillons |
| E5 | `page_seal`, `page_key` (E5.4a, faite) ; triggers d'immutabilité complets, `trg_document_state`, `trg_documented_fact_requires_source` (E5.5, faite) |
| E6 | `page_text`, index FTS privés, `block_derivative` |
| E7 | `imported_file`, `import_page_preview` |
| E8 | Triggers de scellement du document, `v_page_errata` |
| E10 | `publication_request`, `publication_scope_item`, `publication_authorization`, `publication_policy` (+ règles globales), `publication_check_run`, `publication_check_result`, `v_publication_run_ready` |
| E11 | Base publique §16 sauf `pub.incoming_report` (E11.1, faite : migration `e11_1_public_tables`, ADR 0066) ; `publication`, `publication_page`, `public_representation`, `publication_history` (E11.2a, faite : migration `e11_2a_private_publisher`, ADR 0067) |
| E12 | `page_withdrawal`, `publication_report` et `pub.incoming_report` (E12.2a, faite : migrations `e12_2a_private_pub_report` et `e12_2a_public_incoming_report`, ADR 0086) |
| E13 | Fonctions de supervision (§15.3), index d'intégrité ; `document_export` et la valeur `export_package` de `file_role` (E13.4a, faite : migration `e13_4a_private_document_export`, ADR 0093) |

---

## 24. Précisions DB-xx

À reporter dans un ADR (`docs/adr/`) au moment de l'epic concerné.

| ID | Précision | Raison |
|---|---|---|
| DB-01 | `app_owner` sans connexion en production en dehors des migrations | Réduire la surface d'un rôle propriétaire |
| DB-02 | La RLS ne porte que l'isolation par organisation ; les règles fines (R1, H-21, quarantaine) sont dans `AccessPolicy.filter_query()` | Garder des politiques RLS simples et sûres ; les règles fines dépendent du rôle et du document |
| DB-03 | `outbox_event` et `processed_event` sans RLS | Le dispatcher traite toutes les organisations ; ces tables ne contiennent que des identifiants |
| DB-04 | Contexte de plateforme `app.platform_scope` sans organisation | Supervision et chaîne `platform` sans accès au contenu |
| DB-05 | Type `consent_scope` au lieu d'un `CHECK` texte | Cohérence avec les autres états |
| DB-06 | Rôles de fichier `word_positions` et `check_evidence` ajoutés | Positions des mots (surlignage) et preuves de contrôle |
| DB-07 | `file_object.scan_state` (et type `scan_state`) | L'état de vérification d'un téléversement (dossier §7.2) n'avait pas de colonne |
| DB-08 | `membership_role.organization_id` | Permettre la RLS sur cette table |
| DB-09 | Table `upload` | Suivre un téléversement multipart repris en connexion faible |
| DB-10 | Index unique partiel sur `draft_position` | Ordre des brouillons sans doublon |
| DB-11 | `block.sacred_archive_requested` | Matérialiser la case « à la demande de la communauté » |
| DB-12 | `validated`/`rejected` exigent `validated_by` pour tout contenu | Une validation a toujours un auteur humain (extension d'INV-7) |
| DB-13 | Noms de personnes concernées et contacts de signalement chiffrés (`*_enc bytea`) | Données personnelles (dossier §5.4) |
| DB-14 | Unicité du texte courant **par bloc** (et non par bloc et moteur) | Un seul texte fait référence pour la recherche |
| DB-15 | L'effacement cryptographique n'est possible que pour motif légal ou données personnelles | Le savoir sacré se retire, la destruction relève d'une obligation légale |
| DB-16 | `publication_policy.id` comme clé, unicité partielle globale / par organisation | Une clé primaire ne peut pas contenir de colonne NULL |
| DB-17 | Aucun extrait de contenu dans `publication_check_result.details` | Les résultats sont lus par la supervision ; les preuves vont dans un fichier chiffré |
| DB-18 | Slug public unique parmi les publications actives seulement | Republier un document après retrait |
| DB-19 | `audit_log.actor_system` | Tracer les opérations des workers sans faux utilisateur |
| DB-20 | Table `notification` | « L'auteur est notifié » (H-03, imports, retraits) |
| DB-21 | Purge des événements outbox dispatchés après 90 jours | Le journal métier reste la trace durable |
| DB-22 | L'archivage vérifie la cohérence du numéro avec le compteur du document | Double garantie d'INV-2 |
| DB-23 | Un document scellé ne change plus, sauf sa visibilité interne | Pouvoir restreindre un fonds sensible après coup |
| DB-24 | Préfixes d'ordre des triggers (`trg_a_…`, `trg_z_…`) | PostgreSQL ordonne les triggers alphabétiquement |
| DB-25 | Seules les fonctions de supervision et de localisation pour la modération sont `SECURITY DEFINER` (liste exacte de quatre fonctions vérifiée par test, E13.5b et E13.5c, ADR 0094 et 0095) ; elles lisent chaque organisation sous sa propre RLS | Éviter tout contournement de la RLS |
| DB-26 | Table `pub.oai_record` | OAI-PMH doit exposer les suppressions |
| DB-27 | Règle d'avertissement non disponible en phase 1 active mais renvoyant `skipped` ; règle bloquante sans objet en phase 1 (`consent.living_person_sheet`) inactive jusqu'à la phase 2 | Un `skipped` n'est jamais un succès (INV-11) : l'utilisateur voit ce qui n'a pas été vérifié, sans bloquer toute publication par une règle sans objet |
