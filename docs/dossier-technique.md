# Dossier technique d'implémentation — Plateforme d'archivage orientée recherche

> **Version** 1.0 — 30/11/2026 · **Rédigé à partir de** : *Document global — Gestion d'archivage orientée recherche* (décisions de Gael arrêtées au 23/11).
> **Destinataire principal** : Claude Code (et toute équipe de développement) chargé d'implémenter la plateforme.
> **Produit** : Kimoko ✅ (décision du 30/11/2026). Nom technique : `kimoko` (paquet Python, commande, realm), préfixe `kimoko-` (images, conteneurs) et `KIMOKO_` (variables).

---

## Sommaire

0. [Comment lire ce dossier](#0-comment-lire-ce-dossier)
1. [Hypothèses retenues sur les points encore ouverts](#1-hypothèses-retenues-sur-les-points-encore-ouverts)
2. [Invariants non négociables](#2-invariants-non-négociables)
3. [Stack technique recommandée et justification](#3-stack-technique-recommandée-et-justification)
4. [Architecture](#4-architecture)
5. [Sécurité, isolation et droits](#5-sécurité-isolation-et-droits)
6. [Modèle de données](#6-modèle-de-données)
7. [API : principes, endpoints et contrats](#7-api--principes-endpoints-et-contrats)
8. [Conception des modules](#8-conception-des-modules)
9. [Arborescence du dépôt](#9-arborescence-du-dépôt)
10. [Plan de phasage en epics et tâches](#10-plan-de-phasage-en-epics-et-tâches)
11. [Conventions de code](#11-conventions-de-code)
12. [Stratégie de tests](#12-stratégie-de-tests)
13. [Exploitation, déploiement et observabilité](#13-exploitation-déploiement-et-observabilité)
14. [Glossaire métier → technique](#14-glossaire-métier--technique)
15. [Annexe : CLAUDE.md](#15-annexe--claudemd)

---

## 0. Comment lire ce dossier

- **Ce qui est marqué ✅** reprend une décision de Gael (document global). Elle ne se discute pas pendant l'implémentation.
- **Ce qui est marqué 🟡 HYPOTHÈSE H-xx** est une valeur par défaut choisie par l'architecte pour lever une ambiguïté. Elle est implémentée telle quelle, mais isolée (paramètre, table de référence, ou module dédié) pour pouvoir changer sans refonte. Toute hypothèse est listée en section 1 et reprise dans `docs/adr/`.
- **Phase 1 = noyau (MVP)**. Tout ce qui est phase 2 et plus est décrit pour que le **modèle de données et les frontières de modules soient prêts**, mais n'est pas à coder avant le critère de passage (500 pages archivées, 30 utilisateurs actifs).
- Les mots en `police code` sont des identifiants à utiliser tels quels dans le code (tables, enums, endpoints).
- Vocabulaire : le code est en **anglais** (identifiants), l'interface et la documentation sont en **français**. La table de correspondance est en section 14.

---

## 1. Hypothèses retenues sur les points encore ouverts

### 1.1 Les cinq incohérences encore ouvertes (section 7.1 du document global)

| N° | Sujet | 🟡 Valeur par défaut retenue | Où c'est isolé dans le code |
|---|---|---|---|
| **H-01** (incoh. 6) | Liste des niveaux de validation | `proposed` (proposition), `under_review` (à examiner), `validated` (validée), `contested` (contestée), `rejected` (rejetée). « Réfuté » n'est **pas** un niveau de validation : c'est un état du cycle d'une idée (`refuted`, section 8.9). Transitions : `proposed → under_review → validated / rejected` ; `validated → contested → validated / rejected` ; `rejected` est terminal sauf réexamen par comité (`rejected → under_review`). | Enum PostgreSQL `validation_level` + table `validation_transition_rule` (transitions autorisées en données, pas en dur). |
| **H-02** (incoh. 9, q. 7.2-1) | Retrait d'une page archivée dans les cas extrêmes | **Oui, mais sans suppression silencieuse.** Une page archivée peut passer à l'état `withdrawn` (« retirée ») uniquement pour motif légal, données personnelles ou savoir sacré, sur **double validation** : administrateur d'organisation + archiviste référent (ou DPO). Effets : le numéro de page reste réservé, une mention « Page retirée le JJ/MM/AAAA — motif : … » reste visible à sa place, l'empreinte et l'entrée de journal sont conservées, toute publication de la page est retirée. Le contenu est **mis en quarantaine** (accessible seulement aux deux rôles valideurs). La destruction physique, si elle est imposée (ordre légal), se fait par **effacement cryptographique** (destruction de la clé de chiffrement propre à la page), ce qui reste compatible avec un stockage immuable (WORM). | Module `archiving`, service `PageWithdrawalService`, état `withdrawn` de l'enum `page_state`, table `page_withdrawal`. |
| **H-03** (incoh. 10, q. 7.2-4) | Pages ajoutées après une autorisation « document entier » | **Publiées sans nouvelle validation humaine** si toutes les règles de contrôle bloquantes réussissent. Si un contrôle échoue **ou est incertain**, la page passe en `needs_correction` et l'auteur est notifié ; elle n'est pas publiée tant qu'une personne habilitée n'a pas tranché. L'auteur peut désactiver l'inclusion automatique (`include_future_pages = false`) à tout moment. | Paramètre d'organisation `publication.auto_publish_future_pages` (défaut `true`) + logique dans `publication.workflows.future_pages`. |
| **H-04** (incoh. 11) | Sources externes de la veille | **Aucune en phase 1 et 2.** En phase 3, un connecteur générique (`ExternalSourceConnector`) n'ingère que des **métadonnées et liens** (jamais de texte intégral) depuis des sources à licence ouverte et API publique (pistes : OAI-PMH d'archives ouvertes, HAL, OpenAlex). Chaque connecteur déclare sa licence et ses droits d'usage dans un registre ; un connecteur sans licence déclarée ne peut pas être activé. | Module `watch` (phase 3), table `external_source_connector` avec colonne `license` obligatoire. |
| **H-05** (incoh. 12, q. 7.2-9) | Accès des visiteurs à l'immersion | **Oui, en mode individuel et en lecture seule sur le contenu publié uniquement**, à partir de la phase 2, avec quota d'usage IA par compte. Les visiteurs (organisation principale) ne créent pas d'immersion collaborative et ne peuvent pas faire valider de contributions ; leurs idées restent privées. | Rôle `visitor` + politique `immersion.visitor_mode` ; l'immersion d'un visiteur interroge **uniquement l'index public**. |

### 1.2 Autres questions ouvertes (section 7.2) — valeurs par défaut

| N° | Question | 🟡 Valeur par défaut |
|---|---|---|
| H-06 | Page d'erratum en fin de document | **Oui**, comme décrit (R3, P7). Une page d'erratum est une page normale avec `corrects_page_id` ; la page corrigée affiche un renvoi calculé (pas de modification de la page scellée). |
| H-07 | Réordonner les pages en construction ; chapitres | **Réordonnancement oui** (drag-and-drop) parmi les pages en construction, toujours après la dernière page archivée. **Archivage dans l'ordre** : archiver une page en construction lui attribue le prochain numéro définitif ; l'interface propose d'archiver dans l'ordre affiché. **Chapitres** : non en phase 1 ; un champ `section_label` libre sur la page permet un regroupement visuel. **Archivage groupé** : oui, sélection multiple → une transaction par page, même campagne de confirmation. |
| H-08 | Contributeur invité en phase 1 | **Oui** (coût faible). Il prépare des pages en construction ; **seul l'auteur archive et scelle** (ou un administrateur pour un fonds institutionnel). |
| H-09 | Niveaux intermédiaires entre privé et public | **Non en phase 1** (privé à l'organisation ↔ public). Le modèle prévoit une colonne `audience` (`org`, `public`) extensible (`team`, `named_users`, `institution`) sans migration de structure. |
| H-10 | Suite d'un document scellé (tome 2) | **Oui** : `document.continues_document_id` (lien affiché « Suite de… / Suite : … »). |
| H-11 | Consentements côté public | **Déclaration obligatoire** de l'auteur pour toute personne identifiable ; **pièce justificative obligatoire** pour les savoirs communautaires (principes CARE). Le contrôle `consent` est bloquant si un bloc est marqué `community_knowledge` sans preuve, ou `sacred` (jamais publiable). |
| H-12 | Modération du portail | **Signalement** public (bouton « Signaler ») → file de traitement de l'organisation émettrice ; l'exploitant peut **suspendre** une publication (sans accès au contenu privé). |
| H-13 | Livrables d'immersion | **Pas automatiques** : action explicite « Enregistrer comme document », qui crée un document en construction, archivable puis publiable. |
| H-14 | Langage du socle | **Python 3.12 (FastAPI)** pour le back-end, **TypeScript (React)** pour le front-end. Justification en section 3. |
| H-15 | Déploiement | **Sur site ou chez un hébergeur du pays**, en conteneurs (Docker Compose pour le pilote, Kubernetes possible plus tard mais hors périmètre ✅). Une instance = plusieurs organisations. |
| H-16 | Langues | Interface **français** en phase 1, internationalisation (i18n) prête dès le départ (`fr` par défaut, `en` en second) ; contenus multilingues acceptés (champ `language` par bloc, code BCP 47). |
| H-17 | Horodatage | Horodatage serveur (UTC, horloge synchronisée NTP) + chaînage dans le journal en phase 1. **Horodatage qualifié RFC 3161** (autorité tierce) prévu en option phase 2 via une interface `TimestampAuthority`. |
| H-18 | Identifiants pérennes | Identifiant interne UUIDv7 + **identifiant public lisible** `{org_slug}/{doc_slug}/p/{numéro}`. ARK/DOI en phase 3 via une table `persistent_identifier`. |
| H-19 | Archivage d'une page « PDF » multi-pages dans un bloc | Un bloc PDF est conservé tel quel (PDF/A), affiché comme une seule page de la plateforme. L'import (R10–R12), lui, découpe un PDF en autant de pages que de pages PDF. |
| H-20 | Ordre des opérations à l'archivage | L'OCR/transcription n'est **pas** dans l'empreinte de scellement (c'est un dérivé recalculable, §2.7 du doc global). Le scellement porte sur le **manifeste de la page** (métadonnées + empreintes de chaque fichier de bloc + représentation archivable). |

> Toutes ces hypothèses sont à reporter dans `docs/adr/0001-hypotheses-initiales.md` au premier commit. Si Gael en tranche une autrement, on crée un ADR qui la remplace.

---

## 2. Invariants non négociables

Ces règles sont la colonne vertébrale du système. Chacune doit être **garantie à deux niveaux** : dans le code applicatif **et** dans la base de données (contrainte, trigger, droits) ou par construction (séparation physique). Chacune a au moins un test automatisé dédié (section 12).

| ID | Invariant | Garantie applicative | Garantie structurelle |
|---|---|---|---|
| **INV-1** | Une page archivée ne peut être ni modifiée, ni remplacée, ni supprimée (R2, R3). | Les services refusent toute écriture sur une page `archived`. | Trigger PostgreSQL `trg_page_immutable` qui lève une exception sur `UPDATE`/`DELETE` de colonnes scellées si `state <> 'draft'` ; idem sur `block`. Objets stockés dans un compartiment avec **verrouillage d'objet** (MinIO Object Lock, mode *governance*). |
| **INV-2** | Le numéro d'une page archivée ne change jamais (R6). | Attribution par séquence par document, sous verrou. | Contrainte `UNIQUE (document_id, number)` + trigger d'immutabilité. |
| **INV-3** | Rien n'est public par défaut ; seul l'archivé peut être publié (R14). | Le module Publication refuse un périmètre contenant une page non archivée. | Le portail et l'API publique lisent **une autre base** (`kimoko_public`) et **un autre compartiment** ; ils n'ont **aucun identifiant de connexion** vers la base et le stockage privés. |
| **INV-4** | Les autorisations s'appliquent avant toute recherche, tout affichage et tout traitement automatique, y compris l'envoi à une IA (R21). | Toute lecture passe par `AccessPolicy` ; la couche IA n'accepte que des `AuthorizedPassage` (type qui ne peut être construit que par le filtre de droits). | Row-Level Security PostgreSQL par organisation (`app.current_org_id`). |
| **INV-5** | Les données de chaque organisation sont strictement isolées (R21) ; l'administration centrale n'a aucun accès implicite aux fonds privés. | Contexte de requête obligatoire (`TenantContext`). | RLS sur toutes les tables portant `organization_id` ; le rôle `central_supervisor` n'a aucune politique RLS sur les tables de contenu. |
| **INV-6** | Toute opération est inscrite dans un journal en ajout seul, chaîné par empreinte (R20). | `AuditLog.append()` appelé dans la **même transaction** que l'opération. | Table `audit_log` : `REVOKE UPDATE, DELETE` pour le rôle applicatif + trigger de refus + colonne `prev_hash`. Vérification périodique de la chaîne. |
| **INV-7** | L'IA propose, ne valide jamais ; elle ne peut pas marquer « fait documenté » sans source vérifiable. | La couche IA ne renvoie que des objets `origin='ai'`, `validation='proposed'`. | Contrainte `CHECK` : `NOT (origin = 'ai' AND validation_level = 'validated' AND validated_by IS NULL)` ; contrainte : `status='documented_fact'` ⇒ au moins une source de type page archivée (vérifiée par trigger). |
| **INV-8** | Un bloc publié sans source affiche « Non sourcé » (R18). | Calcul à la génération de la copie publique (`is_unsourced`). | Colonne `pub_block.is_unsourced NOT NULL`. |
| **INV-9** | Un visiteur ne peut jamais obtenir un extrait d'une page privée, même indirectement (fiche, compteur, suggestion, alerte, réponse IA). | Les fonctions de comptage et d'agrégation passent aussi par le filtre de droits. | Séparation physique de l'index public (INV-3) + tests « canari » (section 12.4). |
| **INV-10** | Sceller un document est définitif ; aucune page ne peut ensuite être ajoutée (R9). | Service `DocumentSealService`. | Trigger : `INSERT INTO page` refusé si `document.sealed_at IS NOT NULL`. |
| **INV-11** | Un contrôle incertain ou non exécuté n'est jamais un succès (§3.4). | Enum `check_outcome` : `passed`, `failed`, `uncertain`, `error`, `skipped` ; seul `passed` compte comme réussite. | Vue `v_publication_ready` qui exige `passed` pour toutes les règles bloquantes actives. |
| **INV-12** | Un savoir marqué sacré n'est jamais publié. | Contrôle bloquant `consent.sacred`. | Contrainte : `pub_block` ne peut référencer un bloc `sensitivity='sacred'` (vérifié par le générateur ; test dédié). |

---

## 3. Stack technique recommandée et justification

Contraintes ✅ : open source uniquement, hébergeable sur site, pas de DevExpress XAF, PostgreSQL, stockage S3 (MinIO), OCR Tesseract/PaddleOCR, Whisper, application unique découpée en modules, PWA pour connexion faible, pas de Kafka/Kubernetes en phase 1.

### 3.1 Tableau de la stack

| Couche | Choix | Version cible | Pourquoi |
|---|---|---|---|
| Langage back-end | **Python** | 3.12 | 🟡 H-14. L'essentiel de la valeur métier (OCR, transcription, extraction d'entités, embeddings, PDF/A, détection de données personnelles, IA locale) vit dans l'écosystème Python. Un seul langage côté serveur évite un service « IA » séparé dans un autre langage. |
| Framework API | **FastAPI** + **Pydantic v2** | ≥ 0.115 | Typage fort, OpenAPI généré automatiquement (contrat partagé avec le front), asynchrone. |
| ORM / migrations | **SQLAlchemy 2.0** (style typé) + **Alembic** | 2.0.x | Mûr, supporte RLS, triggers et types PostgreSQL avancés (enum, JSONB, tsvector, pgvector). |
| Base de données | **PostgreSQL** | 16 | ✅. Extensions : `pgcrypto`, `unaccent`, `pg_trgm`, `pgvector` (phase 2), `btree_gist`. |
| Recherche plein texte | **PostgreSQL FTS** (config `french` + `unaccent`) | — | ✅ « au départ ». Suffisant pour ~10 000 pages. Interface `SearchBackend` pour passer à **OpenSearch** plus tard. |
| Recherche par le sens | **pgvector** (phase 2) | ≥ 0.7 | ✅. Index HNSW. |
| File de tâches | **Procrastinate** (file de tâches sur PostgreSQL) | ≥ 2.x | ✅ « file de tâches simple pour le pilote » : aucune infrastructure en plus (pas de Redis/RabbitMQ), transactionnel avec la base, idempotence facile. Remplaçable par Kafka plus tard via l'outbox. |
| Stockage objet | **MinIO** (API S3) + **Object Lock** | récent | ✅. Verrouillage d'objet pour l'immutabilité, réplication de site pour la 2ᵉ copie. Client : `boto3` / `aioboto3`. |
| Identité / SSO | **Keycloak** (OpenID Connect) | ≥ 25 | Open source, fédération avec les comptes d'établissement (SAML/OIDC) ✅ « connexion avec le compte de l'établissement », MFA. Keycloak gère **l'identité**, l'application gère **les rôles par organisation** (multi-tenant). |
| Gestion des clés | **OpenBao** (fork open source de Vault), moteur *transit* | ≥ 2.x | Chiffrement d'enveloppe par organisation et effacement cryptographique (H-02). En pilote, un fournisseur `LocalKeyProvider` (clé maître sur fichier protégé) est acceptable derrière la même interface. |
| Conversion bureautique | **LibreOffice** headless (`soffice --convert-to pdf`) | 24.x | Word/Excel/PowerPoint → PDF (R11). |
| OCR + PDF/A | **OCRmyPDF** (Tesseract `fra`, `eng`, + langues locales si disponibles) | ≥ 16 | Produit directement du PDF/A avec couche texte et sorties hOCR (positions des mots ✅). **PaddleOCR** en moteur alternatif derrière l'interface `OcrEngine`. |
| Validation PDF/A | **veraPDF** | ≥ 1.26 | Vérifie la conformité PDF/A avant scellement. |
| Rendu de page saisie → PDF/A | **WeasyPrint** (`pdf_variant="pdf/a-3b"`) | ≥ 62 | Génère la représentation archivable d'une page composée de blocs (HTML/CSS → PDF/A). |
| Images | **Pillow**, **pyvips** (miniatures et versions légères), **ImageMagick** en secours | — | TIFF/JPEG haute qualité conservés ; dérivés WebP/AVIF légers. |
| Audio | **ffmpeg** (normalisation FLAC + dérivé Opus léger) ; **faster-whisper** (Whisper, horodatage par mot) | — | ✅ audio court + transcription. |
| Antivirus | **ClamAV** (`clamd`) | — | Contrôle « Sécurité » (§3.4). |
| Métadonnées cachées | **exiftool**, **qpdf**, **mat2** | — | Contrôle et nettoyage des métadonnées cachées dans la copie publique. |
| Données personnelles | **Microsoft Presidio** (open source, MIT) + reconnaisseurs regex locaux (numéros d'identité du pays pilote) + **spaCy** `fr_core_news_lg` | — | Contrôle « Confidentialité ». |
| Extraction d'entités (phase 2) | **spaCy** + **GLiNER** (zero-shot) ; option LLM via la couche IA | — | Calcul une seule fois à l'archivage ✅. |
| Couche IA (phase 2) | Module interne `ai` avec fournisseurs interchangeables : **Ollama** / **vLLM** (modèles ouverts sur site), ou API distante si l'organisation l'autorise | — | ✅ « couche IA unique, remplaçable ». Embeddings : `BAAI/bge-m3` (multilingue) en local. |
| Front-end privé | **React 18 + TypeScript + Vite**, **TanStack Router** + **TanStack Query**, **vite-plugin-pwa** (Workbox), **Dexie** (IndexedDB) | — | Application web progressive hors connexion ✅ (P11). Ecosystème le plus documenté, donc le plus fiable pour une implémentation par Claude Code. |
| Portail public | **Next.js** (App Router, rendu serveur) | 15 | Les pages publiques et les citations stables doivent être indexables par les moteurs de recherche et légères sur mobile ; le rendu serveur réduit le JavaScript envoyé. Le portail n'appelle **que** l'API publique. |
| UI partagée | **Tailwind CSS** + **shadcn/ui** (Radix), **react-i18next** | — | Accessibilité (Radix), composants copiés dans le dépôt (pas de dépendance opaque). |
| Éditeur de page | **TipTap** (ProseMirror) pour les blocs texte ; gestion des blocs par une liste ordonnée maison | 2.x | Blocs typés avec visibilité et source par bloc (écran « Éditeur de page »). |
| Visionneuse | **PDF.js** ; **OpenSeadragon** pour les images haute définition | — | Consultation page par page, surlignage du passage (positions hOCR). |
| Reverse proxy | **Caddy** (TLS automatique) ou **Nginx** | — | Terminaison TLS, en-têtes de sécurité. |
| Observabilité | **OpenTelemetry** → **Prometheus** + **Grafana** + **Loki** | — | Traces, métriques, journaux techniques (distincts du journal métier). |
| Sauvegardes | **pgBackRest** (PostgreSQL), réplication MinIO + **restic** vers un site distant | — | ✅ trois copies dont une hors site. |
| Outillage Python | **uv** (dépendances), **ruff** (lint + format), **mypy --strict**, **pytest**, **import-linter** | — | Rapide, reproductible ; `import-linter` garantit les frontières de modules. |
| Outillage JS | **pnpm** (workspaces), **ESLint**, **Prettier**, **Vitest**, **Playwright**, **openapi-typescript** | — | Types du client générés depuis l'OpenAPI. |
| CI | **GitHub Actions** (ou GitLab CI si hébergement sur site) | — | Lint, types, tests, migrations, build des images. |

### 3.2 Alternatives écartées

| Alternative | Pourquoi écartée |
|---|---|
| .NET (ASP.NET Core) | Excellent socle, mais OCR/IA/NLP/PDF/A imposeraient un second service Python ; deux langages serveur pour une petite équipe. Reste une option valable si l'équipe est .NET : l'architecture ci-dessous est transposable (EF Core, Hangfire, etc.). |
| Microservices dès le départ | Contraire à la décision ✅ « application unique découpée en modules » ; coût opérationnel injustifié pour 50 utilisateurs. |
| Elasticsearch | Licence non open source au sens strict selon les versions ; OpenSearch est la cible si PostgreSQL FTS ne suffit plus. |
| Redis + Celery | Ajoute une infrastructure ; Procrastinate sur PostgreSQL suffit et partage la transaction (cohérence avec l'outbox). |
| Une seule application front (SPA) pour privé et public | Le portail doit être indexable (SEO) et ne jamais embarquer de code ou de configuration de l'espace privé ; la séparation des applications renforce INV-3. |

---

## 4. Architecture

### 4.1 Vue d'ensemble (composants)

```mermaid
flowchart LR
  subgraph Clients
    W[App web privée<br/>React PWA]
    P[Portail public<br/>Next.js SSR]
    H[Moissonneurs OAI-PMH<br/>et API publique]
  end

  subgraph Edge
    RP[Reverse proxy<br/>Caddy / TLS]
  end

  subgraph Prive["Zone privée (réseau interne)"]
    API[API privée<br/>FastAPI — monolithe modulaire]
    WK[Workers<br/>Procrastinate]
    KC[Keycloak<br/>OIDC]
    KMS[OpenBao<br/>transit]
    DB[(PostgreSQL<br/>kimoko_private)]
    S3P[(MinIO<br/>buckets privés<br/>Object Lock)]
    AV[ClamAV]
    AI[Couche IA<br/>Ollama / vLLM — phase 2]
  end

  subgraph Public["Zone publique (cloisonnée)"]
    PAPI[API publique<br/>FastAPI — lecture seule]
    DBP[(PostgreSQL<br/>kimoko_public)]
    S3U[(MinIO<br/>bucket public)]
  end

  W --> RP --> API
  P --> RP
  RP --> PAPI
  H --> RP
  API --> DB
  API --> S3P
  API --> KC
  API --> KMS
  WK --> DB
  WK --> S3P
  WK --> AV
  WK --> AI
  WK -- "écrit uniquement<br/>(publisher)" --> DBP
  WK -- "écrit uniquement" --> S3U
  PAPI -- "lecture seule" --> DBP
  PAPI -- "lecture seule" --> S3U
```

**Principe clé (INV-3)** : la seule voie entre la zone privée et la zone publique est le **worker de publication** (`publisher`), qui écrit dans `kimoko_public` avec un rôle PostgreSQL `publisher_writer` et dans le bucket public. L'API publique utilise le rôle `public_reader` (SELECT seulement sur `kimoko_public`) et n'a **aucune** chaîne de connexion vers `kimoko_private`. Ainsi, même un bogue de l'API publique ne peut pas exposer une page privée.

### 4.2 Monolithe modulaire : les modules et leurs dépendances

```mermaid
flowchart TB
  core[core<br/>config, db, tenancy, audit, errors, events]
  identity[identity<br/>utilisateurs, organisations, rôles]
  storage[storage<br/>objets, empreintes, chiffrement]
  provenance[provenance<br/>sources, statuts, validation, consentements]
  documents[documents<br/>documents, pages, blocs brouillons]
  archiving[archiving<br/>scellement, import, erratum, retrait]
  ingestion[ingestion<br/>OCR, transcription, dérivés]
  search[search<br/>recherche privée]
  publication[publication<br/>demandes, contrôles, copies publiques]
  public_api[public_api<br/>service séparé]
  knowledge[knowledge<br/>passages, entités, relations — phase 2]
  ai[ai<br/>couche IA — phase 2]
  immersion[immersion — phase 2]
  laboratory[laboratory<br/>laboratoire d'idées — phases 2-3]
  transmission[transmission<br/>transmission — phase 3]
  watch[watch<br/>veille — phase 3]

  identity --> core
  storage --> core
  provenance --> core
  documents --> identity & storage & provenance
  archiving --> documents & storage
  ingestion --> storage & documents
  search --> documents
  publication --> archiving & provenance & storage
  knowledge --> archiving & provenance
  ai --> core
  immersion --> knowledge & search & ai
  laboratory --> immersion & provenance
  transmission --> knowledge & ai
  watch --> search & knowledge
  public_api -.->|aucune dépendance| core
```

Règles (vérifiées par `import-linter`, section 11) :
- Un module n'importe d'un autre module que son **paquet `api`** (façade publique : services et DTO), jamais ses modèles ORM ni ses dépôts.
- Les dépendances suivent le graphe ci-dessus, sans cycle.
- `public_api` est un **service séparé** dans le même dépôt : il ne peut importer que `core.config`, `core.errors` et ses propres modèles (`public_schema`). Il est interdit d'importer `documents`, `archiving`, etc.
- La communication asynchrone entre modules passe par des **événements de domaine** écrits dans l'outbox (`core.events`).

### 4.3 Structure interne d'un module (hexagonale légère)

```
modules/<nom>/
  api.py            # façade : fonctions/services exposés aux autres modules + DTO Pydantic
  router.py         # endpoints HTTP FastAPI (dépend de api.py, jamais l'inverse)
  domain/           # entités métier pures, règles, machines à états (aucun import SQLAlchemy)
  services/         # cas d'usage (orchestrent domain + repositories + audit + events)
  repositories/     # accès base (SQLAlchemy), seul endroit qui connaît les tables
  models.py         # modèles ORM SQLAlchemy
  schemas.py        # schémas Pydantic des requêtes/réponses HTTP
  tasks.py          # tâches asynchrones Procrastinate du module
  policies.py       # règles d'autorisation du module (utilisées par AccessPolicy)
```

### 4.4 Flux principaux

#### 4.4.1 Archiver (sceller) une page — synchrone puis asynchrone

```mermaid
sequenceDiagram
  actor A as Auteur
  participant W as App web
  participant API as API privée
  participant DB as PostgreSQL
  participant S3 as MinIO privé
  participant Q as Workers

  A->>W: « Archiver la page »
  W->>API: POST /pages/{id}/archive:preview
  API->>API: Contrôles R5 (titre, date, auteur, source/Non sourcé, droits, consentements)
  API->>Q: (synchrone court) rendu PDF/A d'aperçu
  API-->>W: aperçu + liste des contrôles + jeton d'archivage (valide 15 min, lié au hash du brouillon)
  A->>W: Confirme « Cette page deviendra définitive »
  W->>API: POST /pages/{id}/archive {archive_token}
  API->>DB: BEGIN ; verrou document ; vérifie hash brouillon = hash du jeton
  API->>S3: copie des fichiers de blocs + PDF/A vers bucket d'archive (Object Lock)
  API->>API: calcule manifeste + SHA-256
  API->>DB: page.state=archived, number=next, sealed_hash, archived_at, archived_by
  API->>DB: audit_log.append(PAGE_ARCHIVED) ; outbox(PageArchived)
  API->>DB: COMMIT
  API-->>W: 200 page archivée (cadenas, empreinte, date)
  Q->>DB: (outbox) PageArchived
  Q->>S3: OCR/transcription → hOCR/ALTO + texte (dérivés)
  Q->>DB: page_text, search_vector ; (phase 2) passages, entités, embeddings
  Q->>Q: si autorisation « pages futures » active → campagne de contrôles (H-03)
```

#### 4.4.2 Publier

```mermaid
sequenceDiagram
  actor A as Auteur
  participant API as API privée
  participant DB as kimoko_private
  participant Q as Workers (checks, publisher)
  participant DBP as kimoko_public
  participant S3U as Bucket public

  A->>API: POST /publication-requests (périmètre)
  A->>API: POST /publication-requests/{id}/authorize (déclaration acceptée)
  API->>DB: état authorized ; outbox(PublicationAuthorized)
  Q->>DB: crée PublicationCheckRun ; exécute chaque règle active
  alt une règle bloquante ≠ passed
    Q->>DB: état needs_correction (ou rejected) ; notification
  else toutes passed
    Q->>Q: génère la copie publique (blocs autorisés, métadonnées nettoyées, texte public)
    Q->>S3U: dépose la copie publique (PDF/A public, dérivés légers)
    Q->>DBP: upsert pub_publication, pub_page, pub_block, pub_search
    Q->>DB: état published ; PublicationHistory ; audit_log
  end
```

#### 4.4.3 Retirer / expirer une publication

`POST /publications/{id}/withdraw` → état `withdrawn` + outbox `PublicationWithdrawn` → le worker `publisher` supprime les lignes de `kimoko_public` (ou les passe `is_active=false` selon la politique de conservation), supprime ou déplace la copie publique hors du bucket servi, purge le cache du proxy (en-tête `Surrogate-Key` / appel de purge), journalise. Une tâche planifiée quotidienne (`publication.expire_due`) traite les `expires_at` dépassés de la même façon. La page archivée n'est jamais touchée.

### 4.5 Déploiement

#### 4.5.1 Pilote (≈ 10 000 pages, 50 utilisateurs) — un serveur + un site de sauvegarde

```mermaid
flowchart LR
  subgraph Site_principal["Serveur principal (hébergeur du pays)"]
    C[Caddy]
    A1[api x2]
    PA[public-api x2]
    PO[portal]
    WE[web (fichiers statiques)]
    WKs[worker-default<br/>worker-ocr<br/>worker-publisher]
    PG[(PostgreSQL 16)]
    M1[(MinIO)]
    KC2[Keycloak]
    OB[OpenBao]
    CL[clamd]
    OBS[Grafana / Prometheus / Loki]
  end
  subgraph Site_secondaire["Site secondaire"]
    M2[(MinIO réplique)]
    PGR[(pgBackRest repo)]
  end
  subgraph Hors_site["Copie hors site"]
    R[(restic — stockage froid chiffré)]
  end
  M1 -- réplication de site --> M2
  PG -- WAL + sauvegardes --> PGR
  M1 -- restic hebdo --> R
```

Dimensionnement indicatif pilote : 8 vCPU, 32 Go RAM, 2 To SSD (stockage objet extensible) ; OCR et transcription sur CPU acceptables à ce volume (Whisper `small`/`medium` en int8). GPU optionnel en phase 2 pour les embeddings et un modèle de langue local.

#### 4.5.2 Conteneurs (`infra/compose/docker-compose.yml`)

| Service | Image | Rôle | Réseau |
|---|---|---|---|
| `proxy` | caddy | TLS, routage `/api` → api, `/public-api`, `/oai` → public-api, `/` → portal, `app.` → web | edge |
| `api` | `kimoko-backend` (cmd `api`) | API privée | edge, private |
| `worker-default` | `kimoko-backend` (cmd `worker --queue default,outbox,fixity`) | tâches générales | private |
| `worker-ingest` | `kimoko-backend-ingest` (image avec Tesseract, LibreOffice, ffmpeg, whisper) | conversion, OCR, transcription | private |
| `worker-publisher` | `kimoko-backend` (cmd `worker --queue publication`) | contrôles + génération + indexation publique ; **seul** service avec accès en écriture à la zone publique | private, public |
| `public-api` | `kimoko-backend` (cmd `public-api`) | API publique + OAI-PMH, lecture seule | edge, public |
| `portal` | `kimoko-portal` | Next.js SSR | edge |
| `web` | `kimoko-web` (Nginx statique) | PWA privée | edge |
| `postgres` | postgres:16 + pgvector | deux bases : `kimoko_private`, `kimoko_public` (même instance en pilote, instances séparées recommandées ensuite) | private, public |
| `minio` | minio | buckets `archive`, `working`, `derivatives`, `public` | private, public |
| `keycloak` | keycloak | identité | edge, private |
| `openbao` | openbao | clés | private |
| `clamav` | clamav | antivirus | private |

Le réseau `public` ne contient que `public-api`, `worker-publisher`, et l'accès aux bases/buckets publics. En pilote (instance PostgreSQL unique), l'isolation repose sur des **rôles PostgreSQL distincts sans droits croisés** et des **clés d'accès MinIO distinctes** avec des politiques de bucket strictes.

#### 4.5.3 Environnements

`dev` (compose local, données factices), `test` (CI, conteneurs éphémères via Testcontainers), `staging` (copie de la configuration de production, données de démonstration), `prod`. Configuration par variables d'environnement (12-factor), secrets via fichiers montés (`*_FILE`), jamais dans le dépôt.

### 4.6 Buckets de stockage objet

| Bucket | Contenu | Object Lock | Chiffrement | Accès |
|---|---|---|---|---|
| `working` | Fichiers des pages en construction, uploads en cours, originaux importés non encore acceptés | non | enveloppe par organisation | api, workers |
| `archive` | Fichiers scellés : originaux importés acceptés, fichiers de blocs, représentation archivable (PDF/A), manifeste JSON | **oui** (governance, rétention illimitée) | enveloppe **par page** (H-02) | api (lecture), workers (écriture à l'archivage uniquement) |
| `derivatives` | Dérivés recalculables : OCR (hOCR/ALTO), texte, miniatures, versions légères | non | enveloppe par organisation | api, workers |
| `public` | Copies publiques et leurs dérivés | non | non (contenu public) ; intégrité par empreinte | worker-publisher (écriture), public-api (lecture) |

Clés d'objet : `{org_id}/{document_id}/{page_id}/{role}/{sha256}.{ext}` (adressage par contenu : un même fichier n'est jamais écrasé ; une clé = une empreinte).

---

## 5. Sécurité, isolation et droits

### 5.1 Authentification

- **Keycloak** est le fournisseur d'identité (OIDC, *Authorization Code + PKCE* pour l'app web ; le portail public fonctionne sans compte, et avec compte visiteur pour les fonctions personnelles).
- Un *realm* unique `kimoko`. Les établissements se fédèrent comme *Identity Providers* (SAML/OIDC). Comptes locaux possibles (auteurs indépendants, communauté) avec MFA recommandé, obligatoire pour `org_admin` et `archivist`.
- L'API valide le jeton JWT (signature JWKS, `aud`, `exp`), puis **charge l'utilisateur et ses adhésions depuis la base applicative**. Les rôles par organisation ne sont **pas** dans le jeton (évite la désynchronisation et les jetons trop gros).
- L'organisation active est choisie par l'utilisateur (en-tête `X-Organization-Id`, vérifié contre ses adhésions). Tout compte créé librement est rattaché à l'**organisation principale** (`organization.is_main = true`) ✅ avec le rôle `visitor`.
- Sessions de l'app web : jeton d'accès court (5 min) + rafraîchissement (rotation). Hors connexion : les brouillons sont créés localement et synchronisés au retour (section 8.12) ; aucune action irréversible (archiver, sceller, publier) n'est possible hors connexion.

### 5.2 Rôles et permissions

Les rôles sont attribués **par organisation** (`membership_role`). Les droits sur un document particulier ajoutent l'auteur et les contributeurs invités (`document_member`).

| Rôle (`role_code`) | Libellé | Portée | Phase |
|---|---|---|---|
| `visitor` | Visiteur | organisation principale | 1 |
| `author` | Auteur | organisation | 1 |
| `guest_contributor` | Contributeur invité | **document** (via `document_member`) | 1 (H-08) |
| `archivist` | Archiviste référent | organisation | 1 |
| `validator` | Validateur (pairs) | organisation | 2 |
| `org_admin` | Administrateur d'organisation | organisation | 1 |
| `central_supervisor` | Supervision centrale | plateforme (politiques, anomalies, **aucun contenu privé**) | 1 |
| `platform_operator` | Exploitant technique | plateforme (sauvegardes, comptes, suspension de publication) | 1 |

Matrice des permissions (phase 1). ✔ = autorisé ; « own » = uniquement sur ses documents ; « inv » = documents où il est invité.

| Permission (`perm`) | visitor | guest_contributor | author | archivist | org_admin | central_supervisor | platform_operator |
|---|---|---|---|---|---|---|---|
| `public.read` (portail) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| `document.create` | | | ✔ | ✔ | ✔ | | |
| `document.read` | | inv | own + archivé de l'org¹ | ✔ org | ✔ org | | |
| `page.draft.write` | | inv | own | | | | |
| `page.archive` | | | own | ✔ (fonds institutionnels) | ✔ (fonds institutionnels) | | |
| `document.seal` | | | own | | ✔ (fonds institutionnels) | | |
| `document.import` | | | ✔ | ✔ | | | |
| `document.invite` | | | own | | ✔ | | |
| `publication.request` | | | own | ✔ | | | |
| `publication.authorize` | | | own ✅ | ✔ (fonds institutionnels) | ✔ | | |
| `publication.withdraw` | | | own | ✔ | ✔ | | |
| `publication.suspend` (modération H-12) | | | | | ✔ | | ✔ |
| `source.type.confirm` | | | | ✔ | | | |
| `consent.manage` | | | own | ✔ | ✔ | | |
| `page.withdraw.request` (H-02) | | | own | ✔ | ✔ | | |
| `page.withdraw.approve` (H-02, double validation) | | | | ✔ | ✔ | | |
| `search.private` | | inv | ✔¹ | ✔ | ✔ | | |
| `audit.read` | | | own (journal de ses documents) | ✔ | ✔ | anomalies agrégées seulement | technique |
| `org.members.manage` | | | | | ✔ | | |
| `policy.manage` (règles de contrôle) | | | | | paramètres org | ✔ (règles globales) | |

¹ 🟡 **H-21** : dans une organisation, un auteur lit **ses** documents et **les pages archivées des autres documents de son organisation** (une archive est faite pour être consultée par ses membres) ; il ne lit jamais les pages **en construction** d'un autre auteur (R1). Un paramètre par document `internal_visibility` (`org` par défaut, `restricted` = auteur + invités + archivistes) permet de restreindre un fonds sensible.

Implémentation : `core.security.AccessPolicy` expose `require(perm, resource)` et `filter_query(perm, query)`. Chaque module déclare ses règles dans `policies.py`. Aucune vérification de droits n'est écrite directement dans un endpoint : l'endpoint appelle un service, le service appelle `AccessPolicy`.

### 5.3 Isolation multi-organisation (RLS)

- Toutes les tables de contenu portent `organization_id UUID NOT NULL`.
- Au début de chaque transaction, l'API exécute `SET LOCAL app.current_org_id = '<uuid>'` et `SET LOCAL app.current_user_id = '<uuid>'`.
- Politique RLS type :

```sql
ALTER TABLE page ENABLE ROW LEVEL SECURITY;
ALTER TABLE page FORCE ROW LEVEL SECURITY;
CREATE POLICY page_tenant_isolation ON page
  USING (organization_id = current_setting('app.current_org_id')::uuid)
  WITH CHECK (organization_id = current_setting('app.current_org_id')::uuid);
```

- Le rôle de connexion de l'API (`app_rw`) n'est **pas** propriétaire des tables et n'a pas `BYPASSRLS`. Les migrations utilisent un rôle `app_owner` distinct.
- Les workers fixent eux aussi `app.current_org_id` à partir de la charge utile de la tâche (chaque tâche porte `organization_id`).
- Seules quelques tables sont globales (sans RLS) : `organization` (lecture filtrée par l'application), `app_user`, `role`, `permission`, `publication_policy` (règles globales), tables de référence.

### 5.4 Chiffrement

- **En transit** : TLS 1.2+ partout (proxy), TLS interne entre services en production.
- **Au repos** : chiffrement disque de l'hôte + **chiffrement d'enveloppe applicatif** des fichiers privés :
  - Chaque organisation a une clé de chiffrement de clés (KEK) dans OpenBao (`transit/keys/org-{id}`).
  - Chaque **page archivée** a sa propre clé de données (DEK, AES-256-GCM), stockée chiffrée par la KEK dans `page_key.wrapped_dek`. Les fichiers de la page dans `archive` sont chiffrés avec cette DEK.
  - Effacement cryptographique (H-02) : suppression de `page_key.wrapped_dek` (et de la version de clé dans OpenBao si nécessaire) → les objets restent dans le stockage immuable mais sont illisibles. L'empreinte SHA-256 (calculée sur le clair) et le journal restent.
  - Les empreintes sont toujours calculées sur le **contenu en clair** (c'est ce qui fait foi et ce qui est exporté).
- Les colonnes sensibles (preuves de consentement, coordonnées de personnes) sont chiffrées au niveau applicatif (`pgcrypto` ou chiffrement côté application avec la DEK d'organisation).

### 5.5 Journal d'audit chaîné (R20)

```
entry_hash = SHA-256( prev_hash || canonical_json({seq, occurred_at, organization_id, actor_id, actor_role, operation, object_type, object_id, details}) )
```

- Une chaîne **par organisation** (plus une chaîne `platform` pour les opérations globales). `seq` est strictement croissant par chaîne ; l'insertion prend un verrou consultatif `pg_advisory_xact_lock(hashtext('audit:'||org_id))`.
- `canonical_json` : JSON trié par clés, sans espaces, UTF-8, dates ISO 8601 UTC en microsecondes (RFC 8785 JCS).
- Tâche planifiée `audit.verify_chain` (quotidienne) : recalcule la chaîne, alerte en cas de rupture.
- Ancrage (phase 2, H-17) : chaque jour, l'empreinte de la dernière entrée est horodatée par une autorité RFC 3161 et conservée dans `audit_anchor`.
- Le journal métier (`audit_log`) est distinct des journaux techniques (Loki). Il ne contient **jamais** de contenu documentaire, seulement des références et des métadonnées d'opération.

### 5.6 Sécurité applicative (liste de contrôle)

- Validation stricte de toutes les entrées (Pydantic, tailles maximales, types MIME vérifiés par *magic bytes* — `python-magic` — et non par l'extension).
- Téléversement direct vers MinIO par **URL présignées** (multipart, reprise possible en connexion faible), puis vérification serveur (taille, empreinte annoncée = empreinte calculée, antivirus) avant tout traitement.
- Les conversions (LibreOffice, Ghostscript via OCRmyPDF, ffmpeg) s'exécutent dans le conteneur `worker-ingest`, **sans réseau sortant**, avec utilisateur non root, limites CPU/mémoire et délai maximal.
- En-têtes : CSP stricte, `X-Content-Type-Options`, `Referrer-Policy`, HSTS. Les fichiers privés sont servis via URL présignées courtes (60 s) avec `Content-Disposition` approprié, jamais par un chemin statique.
- Limitation de débit (proxy + middleware) sur l'API publique et les endpoints d'authentification.
- Les identifiants exposés sont des UUID (pas d'énumération) ; les citations publiques utilisent des *slugs* publics.
- Les messages d'erreur ne révèlent jamais l'existence d'une ressource inaccessible (`404` plutôt que `403` pour une ressource d'une autre organisation ou d'un document non autorisé).
- Registre des traitements (RGPD-like) : table `processing_register` maintenue par l'`org_admin`, exportable.
- Dépendances : `pip-audit` et `pnpm audit` en CI ; images de base minimales et analysées (Trivy).

---

## 6. Modèle de données

### 6.1 Conventions

- PostgreSQL 16, schéma `app` pour la base privée `kimoko_private`, schéma `pub` pour la base publique `kimoko_public`.
- Clés primaires `id UUID` en **UUIDv7** (triable dans le temps, adapté aux gros volumes) générées par l'application (`uuid6` / `uuid_utils`).
- Noms de tables au **singulier**, en `snake_case`, en anglais. Colonnes de date `*_at TIMESTAMPTZ` (UTC). Colonnes de personne `*_by UUID REFERENCES app_user(id)`.
- Colonnes communes : `id`, `organization_id` (sauf tables globales), `created_at`, `created_by`, `updated_at`.
- Les états sont des **enums PostgreSQL**. Les listes susceptibles d'évoluer (types de source, règles de contrôle, rôles) sont des **tables de référence**.
- Cible de volume (100 M documents, ~1 Md de pages à terme) : index pensés pour le partitionnement futur par `organization_id` (HASH) des grandes tables (`page`, `block`, `passage`, `audit_log`). Pas de partitionnement en phase 1, mais **toutes les clés uniques incluent `organization_id`** quand c'est pertinent, pour que le partitionnement soit possible sans changer les contraintes.

### 6.2 Diagramme entité-relation — noyau (phase 1)

```mermaid
erDiagram
  ORGANIZATION ||--o{ MEMBERSHIP : has
  APP_USER ||--o{ MEMBERSHIP : has
  MEMBERSHIP ||--o{ MEMBERSHIP_ROLE : grants
  ORGANIZATION ||--o{ DOCUMENT : owns
  DOCUMENT ||--o{ DOCUMENT_MEMBER : invites
  DOCUMENT ||--o{ PAGE : contains
  DOCUMENT ||--o| IMPORTED_FILE : "created from"
  PAGE ||--o{ BLOCK : contains
  PAGE ||--o| PAGE_SEAL : "sealed by"
  PAGE ||--o| PAGE_KEY : "encrypted with"
  PAGE ||--o{ PAGE_TEXT : "recognized text"
  PAGE }o--o| PAGE : "corrects (erratum)"
  BLOCK ||--o{ BLOCK_SOURCE : cites
  SOURCE ||--o{ BLOCK_SOURCE : "cited by"
  SOURCE }o--o| PAGE : "may reference archived page"
  BLOCK ||--o{ CONSENT : "requires"
  PAGE ||--o{ CONSENT : "requires"
  BLOCK }o--o| FILE_OBJECT : "file"
  PAGE }o--o| FILE_OBJECT : "archival rendition"
  IMPORTED_FILE }o--|| FILE_OBJECT : original
  IMPORTED_FILE }o--|| FILE_OBJECT : rendition
  PUBLICATION_REQUEST ||--o{ PUBLICATION_SCOPE_ITEM : "scope"
  PUBLICATION_REQUEST ||--o{ PUBLICATION_AUTHORIZATION : "authorized by"
  PUBLICATION_REQUEST ||--o{ PUBLICATION_CHECK_RUN : "checked by"
  PUBLICATION_CHECK_RUN ||--o{ PUBLICATION_CHECK_RESULT : produces
  PUBLICATION_REQUEST ||--o| PUBLICATION : "results in"
  PUBLICATION ||--o{ PUBLICATION_PAGE : includes
  PUBLICATION ||--o{ PUBLIC_REPRESENTATION : "public copy"
  PUBLICATION ||--o{ PUBLICATION_HISTORY : "history"
  PUBLICATION_PAGE }o--|| PAGE : "source page"
  STATUS_CHANGE }o--|| BLOCK : "traces (polymorphic)"
  AUDIT_LOG }o--|| ORGANIZATION : chain
```

### 6.3 DDL de référence — base privée (phase 1)

> Ce DDL est la **référence de conception** ; il est implémenté via des migrations Alembic (une migration par epic). Les noms et types doivent être respectés.

```sql
-- =========================================================
-- Extensions et types
-- =========================================================
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE SCHEMA IF NOT EXISTS app;
SET search_path = app;

CREATE TYPE document_state      AS ENUM ('in_construction', 'archived', 'sealed');
CREATE TYPE document_origin     AS ENUM ('direct', 'import');
CREATE TYPE page_state          AS ENUM ('draft', 'archived', 'withdrawn');
CREATE TYPE date_precision      AS ENUM ('day', 'month', 'year', 'decade', 'undated');
CREATE TYPE block_type          AS ENUM ('text', 'image', 'pdf', 'audio');
CREATE TYPE content_status      AS ENUM ('documented_fact', 'interpretation', 'hypothesis',
                                         'emerging_idea', 'experimental_result');
CREATE TYPE content_origin      AS ENUM ('human', 'ai', 'human_ai');
CREATE TYPE validation_level    AS ENUM ('proposed', 'under_review', 'validated',
                                         'contested', 'rejected');              -- H-01
CREATE TYPE sensitivity_level   AS ENUM ('none', 'personal_data', 'identifiable_person',
                                         'community_knowledge', 'restricted', 'sacred');
CREATE TYPE consent_type        AS ENUM ('image_rights', 'personal_data',
                                         'community_fpic',           -- consentement préalable, libre et éclairé
                                         'author_rights', 'other');
CREATE TYPE file_role           AS ENUM ('block_file', 'archival_rendition', 'import_original',
                                         'import_rendition', 'manifest', 'ocr_hocr', 'ocr_alto',
                                         'transcript', 'thumbnail', 'light_copy', 'consent_proof');
CREATE TYPE storage_bucket      AS ENUM ('working', 'archive', 'derivatives');
CREATE TYPE import_state        AS ENUM ('uploaded', 'scanning', 'converting', 'awaiting_review',
                                         'accepted', 'rejected', 'failed');

-- =========================================================
-- Identité et organisations
-- =========================================================
CREATE TABLE organization (
  id                 uuid PRIMARY KEY,
  slug               text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9-]{2,64}$'),
  name               text NOT NULL,
  is_main            boolean NOT NULL DEFAULT false,      -- organisation principale (exploitante)
  hosting_country    char(2) NOT NULL,                    -- ISO 3166-1
  settings           jsonb NOT NULL DEFAULT '{}'::jsonb,  -- cf. 6.7 paramètres
  public_profile     jsonb NOT NULL DEFAULT '{}'::jsonb,  -- page de présentation sur le portail
  created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX one_main_org ON organization (is_main) WHERE is_main;

CREATE TABLE app_user (
  id                 uuid PRIMARY KEY,
  keycloak_sub       text NOT NULL UNIQUE,
  display_name       text NOT NULL,
  email              text NOT NULL,
  orcid              text CHECK (orcid ~ '^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$'),
  locale             text NOT NULL DEFAULT 'fr',
  created_at         timestamptz NOT NULL DEFAULT now(),
  disabled_at        timestamptz
);

CREATE TABLE role (
  code               text PRIMARY KEY,   -- visitor, author, guest_contributor, archivist, validator, org_admin, ...
  label_fr           text NOT NULL,
  scope              text NOT NULL CHECK (scope IN ('organization', 'document', 'platform'))
);

CREATE TABLE membership (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  user_id            uuid NOT NULL REFERENCES app_user(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  revoked_at         timestamptz,
  UNIQUE (organization_id, user_id)
);

CREATE TABLE membership_role (
  membership_id      uuid NOT NULL REFERENCES membership(id),
  role_code          text NOT NULL REFERENCES role(code),
  granted_by         uuid REFERENCES app_user(id),
  granted_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (membership_id, role_code)
);

CREATE TABLE platform_role (       -- central_supervisor, platform_operator
  user_id            uuid NOT NULL REFERENCES app_user(id),
  role_code          text NOT NULL REFERENCES role(code),
  PRIMARY KEY (user_id, role_code)
);

-- =========================================================
-- Fichiers (objets stockés)
-- =========================================================
CREATE TABLE file_object (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  bucket             storage_bucket NOT NULL,
  object_key         text NOT NULL,
  role               file_role NOT NULL,
  media_type         text NOT NULL,           -- détecté par magic bytes
  size_bytes         bigint NOT NULL CHECK (size_bytes >= 0),
  sha256             char(64) NOT NULL,       -- empreinte du contenu en clair
  encryption         text NOT NULL DEFAULT 'org_dek',   -- 'org_dek' | 'page_dek' | 'none'
  format_details     jsonb NOT NULL DEFAULT '{}'::jsonb, -- ex. {"pdfa":"3b","verapdf":"passed"}, dimensions, durée
  created_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organization_id, bucket, object_key)
);
CREATE INDEX file_object_sha ON file_object (organization_id, sha256);

-- =========================================================
-- Documents, pages, blocs
-- =========================================================
CREATE TABLE document (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  slug                   text NOT NULL CHECK (slug ~ '^[a-z0-9-]{2,96}$'),
  title                  text NOT NULL CHECK (length(title) BETWEEN 1 AND 500),
  description            text,
  author_id              uuid NOT NULL REFERENCES app_user(id),
  is_institutional       boolean NOT NULL DEFAULT false,   -- fonds institutionnel (archiviste/admin peuvent archiver/sceller)
  origin                 document_origin NOT NULL,
  state                  document_state NOT NULL DEFAULT 'in_construction', -- dérivé (R8), maintenu par trigger
  internal_visibility    text NOT NULL DEFAULT 'org' CHECK (internal_visibility IN ('org', 'restricted')), -- H-21
  language               text NOT NULL DEFAULT 'fr',
  category               text,                               -- pour filtres portail
  doc_type               text,                               -- livre, fonds, projet de recherche...
  continues_document_id  uuid REFERENCES document(id),       -- H-10 (tome 2)
  next_page_number       integer NOT NULL DEFAULT 1,         -- prochain numéro définitif (INV-2)
  sealed_at              timestamptz,
  sealed_by              uuid REFERENCES app_user(id),
  created_at             timestamptz NOT NULL DEFAULT now(),
  created_by             uuid NOT NULL REFERENCES app_user(id),
  updated_at             timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organization_id, slug),
  CHECK ((state = 'sealed') = (sealed_at IS NOT NULL))
);

CREATE TABLE document_member (     -- contributeurs invités (H-08)
  document_id        uuid NOT NULL REFERENCES document(id),
  organization_id    uuid NOT NULL REFERENCES organization(id),
  user_id            uuid NOT NULL REFERENCES app_user(id),
  role_code          text NOT NULL REFERENCES role(code) CHECK (role_code = 'guest_contributor'),
  invited_by         uuid NOT NULL REFERENCES app_user(id),
  invited_at         timestamptz NOT NULL DEFAULT now(),
  revoked_at         timestamptz,
  PRIMARY KEY (document_id, user_id)
);

CREATE TABLE page (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  document_id        uuid NOT NULL REFERENCES document(id),
  state              page_state NOT NULL DEFAULT 'draft',
  number             integer,                -- NULL tant que draft ; définitif à l'archivage (R6)
  draft_position     integer,                -- ordre des brouillons (H-07), NULL une fois archivée
  title              text NOT NULL DEFAULT '',
  section_label      text,                   -- regroupement visuel (H-07)
  page_date_start    date,                   -- date ou début de période
  page_date_end      date,                   -- fin de période (décennie...)
  date_precision     date_precision NOT NULL DEFAULT 'undated',
  author_label       text,                   -- auteur du contenu (peut différer de l'utilisateur)
  unsourced_accepted boolean NOT NULL DEFAULT false,  -- R5 : acceptation explicite de « Non sourcé »
  corrects_page_id   uuid REFERENCES page(id),        -- erratum (R3, H-06)
  archival_file_id   uuid REFERENCES file_object(id), -- représentation archivable (PDF/A ou image)
  draft_hash         char(64),               -- hash du brouillon (jeton d'archivage)
  sealed_hash        char(64),               -- SHA-256 du manifeste (R2)
  archived_at        timestamptz,
  archived_by        uuid REFERENCES app_user(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  created_by         uuid NOT NULL REFERENCES app_user(id),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (document_id, number),
  CHECK ((state = 'draft') = (number IS NULL)),
  CHECK (state = 'draft' OR (sealed_hash IS NOT NULL AND archived_at IS NOT NULL
                             AND archived_by IS NOT NULL AND archival_file_id IS NOT NULL)),
  CHECK (corrects_page_id IS NULL OR corrects_page_id <> id)
);
CREATE INDEX page_doc_order ON page (document_id, number);
CREATE INDEX page_doc_drafts ON page (document_id, draft_position) WHERE state = 'draft';
CREATE INDEX page_dates ON page (organization_id, page_date_start) WHERE state = 'archived';

CREATE TABLE block (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  page_id            uuid NOT NULL REFERENCES page(id),
  position           integer NOT NULL,
  type               block_type NOT NULL,
  text_content       jsonb,                  -- document TipTap/ProseMirror (type text)
  text_plain         text,                   -- rendu texte brut (indexation)
  file_id            uuid REFERENCES file_object(id),   -- image/pdf/audio
  caption            text,
  language           text NOT NULL DEFAULT 'fr',
  status             content_status NOT NULL DEFAULT 'documented_fact',
  origin             content_origin NOT NULL DEFAULT 'human',
  validation_level   validation_level NOT NULL DEFAULT 'proposed',
  validated_by       uuid REFERENCES app_user(id),
  validated_at       timestamptz,
  sensitivity        sensitivity_level NOT NULL DEFAULT 'none',
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (page_id, position) DEFERRABLE INITIALLY DEFERRED,
  CHECK ((type = 'text') = (text_content IS NOT NULL)),
  CHECK ((type <> 'text') = (file_id IS NOT NULL)),
  CHECK (NOT (origin = 'ai' AND validation_level = 'validated' AND validated_by IS NULL))   -- INV-7
);
-- Note : status='documented_fact' est la valeur par défaut d'un bloc saisi par une personne,
-- mais si le bloc n'a aucune source, l'interface affiche « Non sourcé » (R18) ;
-- un bloc origin='ai' ne peut pas être 'documented_fact' sans source de type archived_page (trigger).

-- =========================================================
-- Sources et traçabilité (R18, R19, §5.1)
-- =========================================================
CREATE TABLE source_type (          -- typologie ✅ (table de référence)
  code               text PRIMARY KEY,
  label_fr           text NOT NULL
);
INSERT INTO source_type VALUES
  ('peer_reviewed',   'Publication évaluée par des pairs'),
  ('institutional',   'Document institutionnel'),
  ('book',            'Ouvrage'),
  ('technical_report','Rapport technique'),
  ('testimony',       'Témoignage'),
  ('oral_source',     'Source orale'),
  ('personal_document','Document personnel');

CREATE TABLE source (
  id                    uuid PRIMARY KEY,
  organization_id       uuid NOT NULL REFERENCES organization(id),
  source_type_code      text NOT NULL REFERENCES source_type(code),
  type_confirmed_by     uuid REFERENCES app_user(id),   -- l'auteur propose, l'archiviste confirme
  type_confirmed_at     timestamptz,
  reference_text        text NOT NULL,                  -- référence bibliographique lisible
  csl_json              jsonb,                          -- référence structurée (CSL-JSON, export RIS/BibTeX)
  url                   text,
  archived_page_id      uuid REFERENCES page(id),       -- lien vers une page archivée de la base
  passage_locator       jsonb,                          -- {"block_id":..., "start":..., "end":...} optionnel
  author_identified     boolean,                        -- indicateurs factuels
  date_known            boolean,
  corroboration_count   integer NOT NULL DEFAULT 0,     -- calculé (phase 2)
  contradiction_count   integer NOT NULL DEFAULT 0,     -- calculé (phase 2)
  created_at            timestamptz NOT NULL DEFAULT now(),
  created_by            uuid NOT NULL REFERENCES app_user(id)
);

CREATE TABLE block_source (
  block_id           uuid NOT NULL REFERENCES block(id),
  source_id          uuid NOT NULL REFERENCES source(id),
  organization_id    uuid NOT NULL REFERENCES organization(id),
  locator            text,              -- page, chapitre, minute d'un enregistrement...
  PRIMARY KEY (block_id, source_id)
);

CREATE TABLE status_change (         -- R19 : traçabilité des changements de statut / validation
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  object_type        text NOT NULL,     -- 'block', 'entity', 'relation', 'contribution', 'idea', ...
  object_id          uuid NOT NULL,
  field              text NOT NULL CHECK (field IN ('status', 'validation_level', 'origin')),
  old_value          text,
  new_value          text NOT NULL,
  reason             text NOT NULL,     -- « pourquoi » obligatoire
  changed_by         uuid NOT NULL REFERENCES app_user(id),
  changed_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX status_change_obj ON status_change (object_type, object_id, changed_at);

CREATE TABLE validation_transition_rule (   -- H-01 : transitions en données
  from_level         validation_level NOT NULL,
  to_level           validation_level NOT NULL,
  required_role      text NOT NULL REFERENCES role(code),
  PRIMARY KEY (from_level, to_level, required_role)
);

-- =========================================================
-- Consentements (R5, §3.4)
-- =========================================================
CREATE TABLE consent (
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  page_id            uuid REFERENCES page(id),
  block_id           uuid REFERENCES block(id),
  subject_kind       text NOT NULL CHECK (subject_kind IN ('person', 'community')),
  subject_label      text NOT NULL,       -- chiffré applicativement si personne
  consent_type       consent_type NOT NULL,
  scope              text NOT NULL CHECK (scope IN ('archive_only', 'archive_and_publish', 'educational_use')),
  proof_file_id      uuid REFERENCES file_object(id),   -- obligatoire si community_fpic (H-11)
  declared_by        uuid NOT NULL REFERENCES app_user(id),
  given_at           date,
  expires_at         date,
  revoked_at         timestamptz,
  local_contexts_label text,              -- étiquette type Local Contexts (TK/BC)
  created_at         timestamptz NOT NULL DEFAULT now(),
  CHECK (page_id IS NOT NULL OR block_id IS NOT NULL),
  CHECK (consent_type <> 'community_fpic' OR proof_file_id IS NOT NULL)
);

-- =========================================================
-- Scellement, clés, texte reconnu
-- =========================================================
CREATE TABLE page_seal (
  page_id            uuid PRIMARY KEY REFERENCES page(id),
  organization_id    uuid NOT NULL REFERENCES organization(id),
  manifest_file_id   uuid NOT NULL REFERENCES file_object(id),  -- manifeste JSON canonique (6.6)
  manifest_sha256    char(64) NOT NULL,                          -- = page.sealed_hash
  hash_algorithm     text NOT NULL DEFAULT 'sha256',
  sealed_at          timestamptz NOT NULL,
  sealed_by          uuid NOT NULL REFERENCES app_user(id),
  tsa_token          bytea,                                      -- RFC 3161 (phase 2, H-17)
  audit_entry_id     uuid NOT NULL
);

CREATE TABLE page_key (                -- H-02 : DEK par page, effacement cryptographique
  page_id            uuid PRIMARY KEY REFERENCES page(id),
  organization_id    uuid NOT NULL REFERENCES organization(id),
  kek_ref            text NOT NULL,      -- 'transit/keys/org-<id>:v3'
  wrapped_dek        bytea,              -- NULL après effacement cryptographique
  shredded_at        timestamptz,
  shredded_by        uuid REFERENCES app_user(id),
  CHECK ((wrapped_dek IS NULL) = (shredded_at IS NOT NULL))
);

CREATE TABLE page_text (               -- dérivé recalculable (§2.7), une ligne par bloc et par moteur
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  page_id            uuid NOT NULL REFERENCES page(id),
  block_id           uuid REFERENCES block(id),
  engine             text NOT NULL,       -- 'tesseract-5.4:fra', 'faster-whisper-medium', 'native-text'
  engine_version     text NOT NULL,
  is_current         boolean NOT NULL DEFAULT true,
  plain_text         text NOT NULL,
  layout_file_id     uuid REFERENCES file_object(id),  -- hOCR/ALTO ou JSON de mots horodatés (positions)
  quality_score      real,                -- confiance moyenne OCR 0..1
  search_vector      tsvector GENERATED ALWAYS AS (to_tsvector('app.french_unaccent', plain_text)) STORED,
  created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX page_text_current ON page_text (block_id, engine) WHERE is_current;
CREATE INDEX page_text_fts ON page_text USING gin (search_vector) WHERE is_current;
-- Configuration FTS : CREATE TEXT SEARCH CONFIGURATION app.french_unaccent (COPY = french);
--   ALTER ... ALTER MAPPING FOR hword, hword_part, word WITH unaccent, french_stem;

CREATE TABLE page_withdrawal (         -- H-02
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  page_id            uuid NOT NULL REFERENCES page(id),
  reason_code        text NOT NULL CHECK (reason_code IN ('legal_obligation', 'personal_data', 'sacred_knowledge')),
  reason_text        text NOT NULL,
  public_notice      text NOT NULL,      -- texte affiché à la place de la page
  requested_by       uuid NOT NULL REFERENCES app_user(id),
  requested_at       timestamptz NOT NULL DEFAULT now(),
  approved_by_admin  uuid REFERENCES app_user(id),
  approved_by_archivist uuid REFERENCES app_user(id),
  executed_at        timestamptz,
  crypto_shred       boolean NOT NULL DEFAULT false,
  CHECK (approved_by_admin IS NULL OR approved_by_admin <> requested_by OR approved_by_archivist IS NOT NULL),
  CHECK (approved_by_admin IS DISTINCT FROM approved_by_archivist)
);

-- =========================================================
-- Import (R10 - R13)
-- =========================================================
CREATE TABLE imported_file (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  document_id            uuid NOT NULL REFERENCES document(id),
  original_file_id       uuid NOT NULL REFERENCES file_object(id),
  original_format        text NOT NULL,
  rendition_file_id      uuid REFERENCES file_object(id),  -- représentation archivable globale (PDF/A)
  conversion_engine      text,                              -- 'libreoffice-24.8 + ocrmypdf-16.5'
  state                  import_state NOT NULL DEFAULT 'uploaded',
  page_count             integer,
  error                  text,
  accepted_by            uuid REFERENCES app_user(id),
  accepted_at            timestamptz,
  created_at             timestamptz NOT NULL DEFAULT now(),
  created_by             uuid NOT NULL REFERENCES app_user(id)
);

CREATE TABLE import_page_preview (      -- une ligne par page convertie, revue page par page (R11)
  imported_file_id   uuid NOT NULL REFERENCES imported_file(id),
  organization_id    uuid NOT NULL REFERENCES organization(id),
  page_index         integer NOT NULL,
  rendition_file_id  uuid NOT NULL REFERENCES file_object(id),  -- PDF/A d'une page ou image
  preview_file_id    uuid NOT NULL REFERENCES file_object(id),  -- miniature
  reviewed           boolean NOT NULL DEFAULT false,
  PRIMARY KEY (imported_file_id, page_index)
);

-- =========================================================
-- Journal (R20) et outbox
-- =========================================================
CREATE TABLE audit_log (
  id                 uuid PRIMARY KEY,
  chain_id           text NOT NULL,       -- 'org:<uuid>' ou 'platform'
  seq                bigint NOT NULL,
  occurred_at        timestamptz NOT NULL,
  organization_id    uuid,
  actor_id           uuid,
  actor_role         text,
  operation          text NOT NULL,       -- ex. PAGE_ARCHIVED, DOCUMENT_SEALED, PUBLICATION_AUTHORIZED (catalogue 6.8)
  object_type        text NOT NULL,
  object_id          uuid,
  details            jsonb NOT NULL DEFAULT '{}'::jsonb,   -- jamais de contenu documentaire
  prev_hash          char(64) NOT NULL,   -- '0'*64 pour la première entrée de la chaîne
  entry_hash         char(64) NOT NULL,
  UNIQUE (chain_id, seq)
);
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM PUBLIC, app_rw;
-- + trigger BEFORE UPDATE OR DELETE → RAISE EXCEPTION 'audit_log is append-only'

CREATE TABLE outbox_event (
  id                 uuid PRIMARY KEY,
  organization_id    uuid,
  event_type         text NOT NULL,       -- PageArchived, PublicationAuthorized, ...
  aggregate_type     text NOT NULL,
  aggregate_id       uuid NOT NULL,
  payload            jsonb NOT NULL,
  occurred_at        timestamptz NOT NULL DEFAULT now(),
  dispatched_at      timestamptz,
  attempts           integer NOT NULL DEFAULT 0
);
CREATE INDEX outbox_pending ON outbox_event (occurred_at) WHERE dispatched_at IS NULL;

CREATE TABLE idempotency_key (           -- requêtes rejouées (connexion faible, synchro PWA)
  key                text NOT NULL,
  user_id            uuid NOT NULL,
  request_hash       char(64) NOT NULL,
  response_status    integer NOT NULL,
  response_body      jsonb NOT NULL,
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, key)
);

CREATE TABLE processing_register (       -- registre des traitements
  id                 uuid PRIMARY KEY,
  organization_id    uuid NOT NULL REFERENCES organization(id),
  name               text NOT NULL,
  purpose            text NOT NULL,
  legal_basis        text NOT NULL,
  data_categories    text[] NOT NULL,
  retention          text NOT NULL,
  updated_at         timestamptz NOT NULL DEFAULT now()
);
```

#### Triggers indispensables (à écrire en PL/pgSQL dans les migrations)

| Trigger | Table | Règle |
|---|---|---|
| `trg_page_immutable` | `page` BEFORE UPDATE/DELETE | Si `OLD.state <> 'draft'` : DELETE interdit ; UPDATE autorisé **uniquement** pour la transition `archived → withdrawn` (colonne `state`) et `updated_at`. Toute autre colonne modifiée → exception `P0001 page_sealed`. |
| `trg_block_immutable` | `block` BEFORE INSERT/UPDATE/DELETE | Interdit si la page parente n'est pas `draft`. Exception : mise à jour de `validation_level`, `validated_by`, `validated_at` **et** `status` (le statut et la validation évoluent indépendamment du scellement ✅ « une hypothèse scellée reste une hypothèse ») — ces colonnes ne font pas partie du manifeste scellé ; toute modification est tracée dans `status_change`. |
| `trg_block_source_immutable` | `block_source` | Interdit l'ajout/suppression de sources sur un bloc archivé. 🟡 **H-22** : ajouter une source après archivage se fait via une **annotation de source** (`source_annotation`, phase 2) qui n'altère pas la page ; « Non sourcé » disparaît alors de l'affichage, et l'annotation est datée et attribuée. |
| `trg_page_insert_sealed_doc` | `page` BEFORE INSERT | Refuse si `document.sealed_at IS NOT NULL` (INV-10). |
| `trg_document_state` | `page` AFTER INSERT/UPDATE | Recalcule `document.state` : `sealed` si scellé, sinon `archived` si ≥ 1 page `archived`/`withdrawn`, sinon `in_construction` (R8). |
| `trg_audit_append_only` | `audit_log` BEFORE UPDATE/DELETE | Exception. |
| `trg_documented_fact_requires_source` | `block` (contrainte différée) | Si `origin IN ('ai','human_ai')` et `status='documented_fact'` : il faut au moins une `block_source` dont `source.archived_page_id IS NOT NULL` (INV-7). |

### 6.4 Tables du module Publication (base privée)

```sql
CREATE TYPE publication_request_state AS ENUM (
  'draft', 'awaiting_authorization', 'authorized', 'checking',
  'needs_correction', 'rejected', 'ready', 'published',
  'suspended', 'withdrawn', 'expired', 'cancelled');
CREATE TYPE scope_item_type  AS ENUM ('document', 'page', 'block');
CREATE TYPE check_outcome    AS ENUM ('passed', 'failed', 'uncertain', 'error', 'skipped');   -- INV-11
CREATE TYPE check_severity   AS ENUM ('blocking', 'warning', 'info');
CREATE TYPE publication_state AS ENUM ('published', 'suspended', 'withdrawn', 'expired');

CREATE TABLE publication_request (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  document_id            uuid NOT NULL REFERENCES document(id),
  state                  publication_request_state NOT NULL DEFAULT 'draft',
  include_future_pages   boolean NOT NULL DEFAULT true,     -- R15 ✅
  requested_by           uuid NOT NULL REFERENCES app_user(id),
  requested_at           timestamptz NOT NULL DEFAULT now(),
  public_title           text NOT NULL,
  public_description     text,
  download_terms         text NOT NULL DEFAULT 'view_only' CHECK (download_terms IN ('view_only', 'download_allowed')),
  license                text,                               -- ex. CC-BY-4.0 ; droits de diffusion (contrôle Identification)
  expires_at             timestamptz
);

CREATE TABLE publication_scope_item (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  request_id             uuid NOT NULL REFERENCES publication_request(id),
  item_type              scope_item_type NOT NULL,
  document_id            uuid REFERENCES document(id),
  page_id                uuid REFERENCES page(id),
  block_id               uuid REFERENCES block(id),
  excluded               boolean NOT NULL DEFAULT false,   -- exclusion explicite à l'intérieur d'un périmètre plus large
  CHECK ( (item_type='document' AND document_id IS NOT NULL AND page_id IS NULL AND block_id IS NULL)
       OR (item_type='page'     AND page_id IS NOT NULL AND block_id IS NULL)
       OR (item_type='block'    AND block_id IS NOT NULL) )
);

CREATE TABLE publication_authorization (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  request_id             uuid NOT NULL REFERENCES publication_request(id),
  authorized_by          uuid NOT NULL REFERENCES app_user(id),
  authorized_role        text NOT NULL REFERENCES role(code),
  authorized_at          timestamptz NOT NULL DEFAULT now(),
  declaration_version    text NOT NULL,       -- version du texte de déclaration de responsabilité accepté
  declaration_accepted   boolean NOT NULL CHECK (declaration_accepted)
);

CREATE TABLE publication_policy (            -- règles de contrôle (globales ou par organisation)
  code                   text NOT NULL,       -- 'integrity.hash', 'scope.exact', 'security.antivirus', ...
  version                integer NOT NULL,
  organization_id        uuid REFERENCES organization(id),   -- NULL = règle globale
  name_fr                text NOT NULL,
  family                 text NOT NULL CHECK (family IN ('integrity','scope','security','privacy',
                                                         'hidden_metadata','quality','identification',
                                                         'consent','sources')),
  severity               check_severity NOT NULL,
  is_active              boolean NOT NULL DEFAULT true,
  parameters             jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (code, version)
);

CREATE TABLE publication_check_run (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  request_id             uuid NOT NULL REFERENCES publication_request(id),
  page_id                uuid REFERENCES page(id),           -- campagne pour une page future (H-03)
  started_at             timestamptz NOT NULL DEFAULT now(),
  finished_at            timestamptz,
  engine_version         text NOT NULL,
  overall_outcome        check_outcome
);

CREATE TABLE publication_check_result (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  run_id                 uuid NOT NULL REFERENCES publication_check_run(id),
  policy_code            text NOT NULL,
  policy_version         integer NOT NULL,
  target_type            text NOT NULL,        -- 'page' | 'block' | 'file' | 'request'
  target_id              uuid,
  outcome                check_outcome NOT NULL,
  severity               check_severity NOT NULL,
  details                jsonb NOT NULL DEFAULT '{}'::jsonb,
  evidence_file_id       uuid REFERENCES file_object(id),
  overridden_by          uuid REFERENCES app_user(id),      -- décision humaine sur un 'uncertain' (H-03)
  override_reason        text,
  FOREIGN KEY (policy_code, policy_version) REFERENCES publication_policy(code, version)
);

CREATE TABLE publication (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  request_id             uuid NOT NULL UNIQUE REFERENCES publication_request(id),
  document_id            uuid NOT NULL REFERENCES document(id),
  public_slug            text NOT NULL,         -- = document.slug par défaut
  state                  publication_state NOT NULL DEFAULT 'published',
  published_at           timestamptz NOT NULL DEFAULT now(),
  expires_at             timestamptz,
  download_terms         text NOT NULL,
  UNIQUE (organization_id, public_slug)
);

CREATE TABLE publication_page (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  publication_id         uuid NOT NULL REFERENCES publication(id),
  source_page_id         uuid NOT NULL REFERENCES page(id),
  public_number          integer NOT NULL,      -- = page.number (citation stable)
  included_block_ids     uuid[] NOT NULL,       -- blocs inclus (vide = page entière)
  is_full_page           boolean NOT NULL,
  public_sha256          char(64) NOT NULL,     -- empreinte de la copie publique de la page
  published_at           timestamptz NOT NULL DEFAULT now(),
  withdrawn_at           timestamptz,
  UNIQUE (publication_id, source_page_id)
);

CREATE TABLE public_representation (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  publication_page_id    uuid NOT NULL REFERENCES publication_page(id),
  kind                   text NOT NULL CHECK (kind IN ('public_copy', 'light_copy', 'thumbnail', 'public_text')),
  public_object_key      text NOT NULL,          -- clé dans le bucket public
  sha256                 char(64) NOT NULL,
  page_count             integer,
  format                 text NOT NULL,
  reused_archival_file   boolean NOT NULL DEFAULT false   -- R16 : page entière → réutilise le fichier archivé
);

CREATE TABLE publication_history (
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  request_id             uuid REFERENCES publication_request(id),
  publication_id         uuid REFERENCES publication(id),
  event                  text NOT NULL,      -- REQUESTED, AUTHORIZED, CHECK_FAILED, PUBLISHED, PAGE_ADDED, SUSPENDED, WITHDRAWN, EXPIRED, REPORTED
  actor_id               uuid REFERENCES app_user(id),
  occurred_at            timestamptz NOT NULL DEFAULT now(),
  details                jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE publication_report (          -- signalement public (H-12)
  id                     uuid PRIMARY KEY,
  organization_id        uuid NOT NULL REFERENCES organization(id),
  publication_id         uuid NOT NULL REFERENCES publication(id),
  public_page_number     integer,
  reason                 text NOT NULL CHECK (reason IN ('illegal', 'personal_data', 'rights', 'error', 'other')),
  message                text,
  reporter_contact       text,
  created_at             timestamptz NOT NULL DEFAULT now(),
  handled_by             uuid REFERENCES app_user(id),
  handled_at             timestamptz,
  resolution             text
);
```

### 6.5 Base publique `kimoko_public` (schéma `pub`)

Elle ne contient **que** ce qui est publié. Elle est reconstructible intégralement à partir de la base privée (commande `publisher rebuild`).

```sql
CREATE SCHEMA pub;

CREATE TABLE pub.organization (
  id uuid PRIMARY KEY, slug text UNIQUE NOT NULL, name text NOT NULL,
  presentation jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE pub.publication (
  id uuid PRIMARY KEY,                       -- = publication.id privé
  organization_id uuid NOT NULL REFERENCES pub.organization(id),
  slug text NOT NULL,
  title text NOT NULL, description text,
  category text, doc_type text, language text,
  document_date_start date, document_date_end date, date_precision text,
  published_at timestamptz NOT NULL, expires_at timestamptz,
  download_terms text NOT NULL, license text,
  public_page_count integer NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  UNIQUE (organization_id, slug)
);

CREATE TABLE pub.page (
  id uuid PRIMARY KEY,                       -- = publication_page.id privé (jamais l'id de la page privée)
  publication_id uuid NOT NULL REFERENCES pub.publication(id),
  number integer NOT NULL,                   -- numéro définitif (citation stable)
  title text, page_date_start date, page_date_end date, date_precision text,
  archived_at timestamptz NOT NULL,          -- « archivée le » de la citation
  citation text NOT NULL,                    -- « Mouyondzi, page 12, archivée le 23/11/2026 »
  is_withdrawn_notice boolean NOT NULL DEFAULT false,  -- H-02 : affiche seulement la mention de retrait
  withdrawn_notice text,
  public_copy_key text, light_copy_key text, thumbnail_key text,
  public_sha256 char(64),
  errata_page_number integer,                -- renvoi vers la page d'erratum publiée
  corrects_page_number integer,
  UNIQUE (publication_id, number)
);

CREATE TABLE pub.block (
  id uuid PRIMARY KEY,
  page_id uuid NOT NULL REFERENCES pub.page(id),
  position integer NOT NULL,
  type text NOT NULL,
  text_html text,                            -- rendu HTML assaini (texte)
  media_key text, caption text, language text,
  status text NOT NULL, origin text NOT NULL, validation_level text NOT NULL,
  validated_by_name text, validated_at timestamptz,
  is_unsourced boolean NOT NULL,             -- INV-8
  sources jsonb NOT NULL DEFAULT '[]'::jsonb,            -- références publiques uniquement
  attribution_labels jsonb NOT NULL DEFAULT '[]'::jsonb  -- étiquettes type Local Contexts
);

CREATE TABLE pub.search_entry (               -- index public distinct ✅
  page_id uuid PRIMARY KEY REFERENCES pub.page(id),
  publication_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  category text, doc_type text, page_date_start date,
  public_text text NOT NULL,                  -- OCR limité aux blocs publiés
  word_positions_key text,                    -- positions publiques pour le surlignage
  search_vector tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('pub.french_unaccent', coalesce(title_cache,'')), 'A') ||
    setweight(to_tsvector('pub.french_unaccent', public_text), 'B')) STORED,
  title_cache text
);
CREATE INDEX pub_search_fts ON pub.search_entry USING gin (search_vector);
CREATE INDEX pub_search_trgm ON pub.search_entry USING gin (public_text gin_trgm_ops);

GRANT USAGE ON SCHEMA pub TO public_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA pub TO public_reader;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA pub TO publisher_writer;
```

### 6.6 Manifeste de scellement d'une page

Fichier JSON canonique (RFC 8785) déposé dans le bucket `archive` ; son SHA-256 est `page.sealed_hash`.

```json
{
  "manifest_version": 1,
  "organization": {"id": "0193…", "slug": "labo-histoire-mouyondzi"},
  "document": {"id": "0193…", "slug": "mouyondzi", "title": "Mouyondzi"},
  "page": {
    "id": "0193…", "number": 12, "title": "Le marché de 1958",
    "date": {"start": "1958-01-01", "end": "1958-12-31", "precision": "year"},
    "author_label": "Collecte communautaire", "section_label": null,
    "corrects_page_number": null, "unsourced_accepted": false
  },
  "blocks": [
    {"position": 1, "type": "text", "language": "fr", "sensitivity": "none",
     "content_sha256": "…", "sources": [{"source_id": "…", "type": "oral_source", "reference": "Entretien avec …, 2025"}]},
    {"position": 2, "type": "image", "file": {"sha256": "…", "media_type": "image/tiff", "size": 48211331}}
  ],
  "archival_rendition": {"sha256": "…", "media_type": "application/pdf", "pdfa": "3b", "verapdf": "passed"},
  "import_original": null,
  "consents": [{"consent_id": "…", "type": "image_rights", "scope": "archive_and_publish"}],
  "sealed_at": "2026-11-23T10:14:03.512345Z",
  "sealed_by": {"id": "…", "display_name": "…", "orcid": null},
  "software": {"name": "kimoko", "version": "1.0.0", "renderer": "weasyprint-62.3"}
}
```

Champs ajoutés à l'exemple (ADR 0035) : `caption` de chaque bloc, `locator` de chaque source, `block_position` et `proof_sha256` de chaque consentement (valide au scellement) ; `content_sha256` et `file` sont exclusifs.

Le contenu des blocs texte est haché via leur rendu canonique (`text_plain` normalisé NFC + JSON ProseMirror canonique). Le statut et le niveau de validation ne sont **pas** dans le manifeste (ils évoluent, cf. trigger `trg_block_immutable`).

### 6.7 Paramètres d'organisation (`organization.settings`)

```json
{
  "publication": {"auto_publish_future_pages": true, "default_license": "CC-BY-NC-4.0", "declaration_version": "2026-11"},
  "archiving":   {"require_source_or_unsourced": true, "allow_bulk_archive": true},
  "ocr":         {"languages": ["fra", "eng"], "engine": "tesseract"},
  "ai":          {"enabled": false, "provider": "local", "allow_remote_provider": false, "monthly_quota_tokens": 0},
  "immersion":   {"visitor_mode": true}
}
```

### 6.8 Catalogue des opérations journalisées (extrait, à compléter)

`USER_INVITED`, `ROLE_GRANTED`, `ROLE_REVOKED`, `DOCUMENT_CREATED`, `DOCUMENT_UPDATED`, `DOCUMENT_SEALED`, `PAGE_CREATED`, `PAGE_DRAFT_UPDATED`, `PAGE_DELETED_DRAFT`, `PAGE_ARCHIVED`, `PAGE_ERRATUM_ADDED`, `PAGE_WITHDRAWAL_REQUESTED`, `PAGE_WITHDRAWAL_APPROVED`, `PAGE_WITHDRAWN`, `PAGE_CRYPTO_SHREDDED`, `IMPORT_UPLOADED`, `IMPORT_ACCEPTED`, `IMPORT_REJECTED`, `SOURCE_TYPE_CONFIRMED`, `STATUS_CHANGED`, `CONSENT_RECORDED`, `CONSENT_REVOKED`, `PUBLICATION_REQUESTED`, `PUBLICATION_AUTHORIZED`, `PUBLICATION_CHECKED`, `PUBLICATION_PUBLISHED`, `PUBLICATION_PAGE_ADDED`, `PUBLICATION_SUSPENDED`, `PUBLICATION_WITHDRAWN`, `PUBLICATION_EXPIRED`, `FILE_ACCESSED` (lecture d'un original privé), `FIXITY_CHECKED`, `FIXITY_FAILED`, `EXPORT_CREATED`, `AI_CALL` (phase 2 : modèle, version, identifiants des passages envoyés).

### 6.9 Modèle de données phase 2 : recherche relationnelle et patrimoine de connaissances

Prévu dès maintenant (noms fixés), migré au démarrage de la phase 2.

```mermaid
erDiagram
  PAGE ||--o{ PASSAGE : "segmented into"
  BLOCK ||--o{ PASSAGE : "located in"
  PASSAGE ||--o| PASSAGE_EMBEDDING : "vector"
  PASSAGE ||--o{ ENTITY_MENTION : mentions
  ENTITY ||--o{ ENTITY_MENTION : "mentioned by"
  ENTITY ||--o{ ENTITY_RELATION : "subject/object"
  ENTITY_RELATION ||--o{ RELATION_EVIDENCE : "justified by"
  PASSAGE ||--o{ RELATION_EVIDENCE : evidence
  PASSAGE_RELATION }o--|| PASSAGE : "from"
  PASSAGE_RELATION ||--o{ PASSAGE_RELATION_MEMBER : "links 2+ passages"
  ENTITY ||--o| ENTITY_SHEET : "fiche"
```

```sql
CREATE TYPE relation_family AS ENUM ('agreement', 'disagreement', 'logic', 'frame');
CREATE TYPE relation_kind   AS ENUM (
  'similarity', 'complementarity', 'explanation',        -- accord
  'opposition', 'nuance', 'exception',                    -- désaccord
  'causality', 'generalization', 'application',           -- logique
  'context', 'chronology', 'definition');                 -- cadre
CREATE TYPE entity_kind AS ENUM ('person', 'place', 'event', 'institution', 'period',
                                 'concept', 'theory', 'discovery', 'family', 'object');

CREATE TABLE passage (                        -- unité de la recherche relationnelle (§2.1)
  id uuid PRIMARY KEY, organization_id uuid NOT NULL,
  page_id uuid NOT NULL REFERENCES page(id),   -- page ARCHIVÉE uniquement (trigger)
  block_id uuid NOT NULL REFERENCES block(id),
  page_text_id uuid NOT NULL REFERENCES page_text(id),
  char_start integer NOT NULL, char_end integer NOT NULL,
  word_start integer NOT NULL, word_end integer NOT NULL,   -- positions OCR
  bbox jsonb,                                   -- zones sur l'image (surlignage)
  text text NOT NULL,
  search_vector tsvector GENERATED ALWAYS AS (to_tsvector('app.french_unaccent', text)) STORED
);
CREATE TABLE passage_embedding (
  passage_id uuid PRIMARY KEY REFERENCES passage(id), organization_id uuid NOT NULL,
  model text NOT NULL, embedding vector(1024) NOT NULL
);
CREATE INDEX passage_embedding_hnsw ON passage_embedding USING hnsw (embedding vector_cosine_ops);

CREATE TABLE entity (
  id uuid PRIMARY KEY, organization_id uuid NOT NULL,
  kind entity_kind NOT NULL, canonical_name text NOT NULL, aliases text[] NOT NULL DEFAULT '{}',
  is_living_person boolean,                     -- fiches de personnes vivantes privées par défaut ✅
  publish_consent_id uuid REFERENCES consent(id),
  status content_status NOT NULL DEFAULT 'interpretation',
  origin content_origin NOT NULL, validation_level validation_level NOT NULL DEFAULT 'proposed',
  validated_by uuid, validated_at timestamptz
);
CREATE TABLE entity_mention (
  id uuid PRIMARY KEY, organization_id uuid NOT NULL,
  entity_id uuid NOT NULL REFERENCES entity(id), passage_id uuid NOT NULL REFERENCES passage(id),
  surface_form text NOT NULL, confidence real, origin content_origin NOT NULL,
  validation_level validation_level NOT NULL DEFAULT 'proposed'
);
CREATE TABLE entity_relation (
  id uuid PRIMARY KEY, organization_id uuid NOT NULL,
  subject_entity_id uuid NOT NULL REFERENCES entity(id), predicate text NOT NULL,
  object_entity_id uuid NOT NULL REFERENCES entity(id),
  valid_from date, valid_to date,
  origin content_origin NOT NULL, validation_level validation_level NOT NULL DEFAULT 'proposed',
  justification text
);
CREATE TABLE relation_evidence (
  relation_id uuid NOT NULL REFERENCES entity_relation(id),
  passage_id uuid NOT NULL REFERENCES passage(id), organization_id uuid NOT NULL,
  PRIMARY KEY (relation_id, passage_id)
);
CREATE TABLE passage_relation (               -- relations entre passages (§4.3), 2 passages ou plus
  id uuid PRIMARY KEY, organization_id uuid NOT NULL,
  family relation_family NOT NULL, kind relation_kind NOT NULL,
  justification text NOT NULL,                  -- obligatoire, affichée
  origin content_origin NOT NULL, validation_level validation_level NOT NULL DEFAULT 'proposed',
  ai_trace_id uuid,                             -- trace IA (modèle, version, prompt hash)
  validated_by uuid, validated_at timestamptz,  -- toujours une personne
  created_by uuid, created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (validation_level NOT IN ('validated', 'rejected') OR validated_by IS NOT NULL)  -- l'IA ne valide jamais
);
CREATE TABLE passage_relation_member (
  relation_id uuid NOT NULL REFERENCES passage_relation(id), passage_id uuid NOT NULL REFERENCES passage(id),
  organization_id uuid NOT NULL, role text NOT NULL DEFAULT 'member',  -- 'claim', 'counter', 'member'
  PRIMARY KEY (relation_id, passage_id)
);
CREATE TABLE source_annotation (              -- H-22 : ajout de source après archivage
  id uuid PRIMARY KEY, organization_id uuid NOT NULL,
  block_id uuid NOT NULL REFERENCES block(id), source_id uuid NOT NULL REFERENCES source(id),
  added_by uuid NOT NULL, added_at timestamptz NOT NULL DEFAULT now(), note text
);
CREATE TABLE ai_trace (                        -- explicabilité IA (§4.1)
  id uuid PRIMARY KEY, organization_id uuid NOT NULL,
  task text NOT NULL, provider text NOT NULL, model text NOT NULL, model_version text NOT NULL,
  prompt_template text NOT NULL, prompt_template_version integer NOT NULL,
  passage_ids uuid[] NOT NULL,                  -- uniquement des passages autorisés
  input_hash char(64) NOT NULL, output jsonb NOT NULL,
  requested_by uuid, created_at timestamptz NOT NULL DEFAULT now(),
  tokens_in integer, tokens_out integer
);
```

**Règle de visibilité stricte des fiches ✅** (implémentée par la fonction `knowledge.visible_sheet(entity_id, viewer)`) : une fiche est visible si au moins une `entity_mention` validée ou proposée pointe vers un passage **accessible au lecteur** ; elle n'affiche que les attributs, relations et mentions dont **toutes** les preuves sont accessibles ; aucun compteur global. Sur le portail, l'équivalent est calculé par le publisher à partir des seules pages publiées (`pub.entity_sheet`, phase 2), jamais à la volée.

### 6.10 Modèle de données phase 2–3 : immersion et laboratoire d'idées

Noms repris du document global (§4.10), en `snake_case` :

| Domaine | Tables | Colonnes clés |
|---|---|---|
| Immersions | `immersion`, `immersion_session`, `immersion_participant`, `immersion_configuration`, `immersion_theme`, `immersion_history` | `immersion.subject`, `question`, `state` (`active`, `paused`, `collaborative`, `archived`), `corpus_scope` (`public_only` pour un visiteur — H-05, `org`) ; `immersion_configuration.orientation` (`neutral`, `thesis`, `antithesis`, `synthesis`, `critique`, `alternative`), `field_opening` (`strict`, `extended`, `interdisciplinary`, `free`), `source_types text[]`, `context jsonb`, `depth smallint` ; `immersion_participant.role` (`initiator`, `participant`, `researcher`, `supervisor`, `validator`, `observer`) |
| Recherche et relations | `research_query`, `research_result`, `document_excerpt`, `excerpt_relation`, `excerpt_group`, `excerpt_ranking`, `research_source` | `document_excerpt` = référence à `passage` (jamais une copie du texte, sauf cache chiffré) + état utilisateur (`pinned`, `excluded`, `group_id`) ; `excerpt_relation` réutilise `passage_relation` |
| Dialogue | `immersion_question`, `immersion_response`, `dialogue_turn`, `knowledge_contribution`, `knowledge_validation`, `research_annotation` | `immersion_question.category` (`comprehension`, `precision`, `confrontation`, `opening`, `reasoning`, `creativity`, `verification`) ; `knowledge_contribution.status`, `origin`, `validation_level` (entrent à `proposed`) ; `dialogue_turn.ai_trace_id` |
| Laboratoire | `research_idea`, `research_hypothesis`, `research_problem`, `experiment_proposal`, `research_conclusion`, `idea_relation`, `idea_vote` | `research_idea.stage` (`idea`, `hypothesis`, `literature_review`, `confrontation`, `experimentation`, `result`, `new_knowledge`), `lifecycle` (`active`, `on_hold`, `abandoned`, `refuted`), `sharing` (`private`, `team`, `community`), `confidential_patent` boolean ; `research_hypothesis.statement`, `falsification_criteria` (obligatoire) ; `idea_vote` (priorisation **uniquement** ✅ option A, aucune incidence sur `validation_level`) |

Toutes portent `organization_id` et RLS. Un visiteur (H-05) a ses immersions dans l'organisation principale avec `corpus_scope='public_only'` ; le moteur de recherche de ces immersions interroge **l'API publique interne** (pas la base privée).

---

## 7. API : principes, endpoints et contrats

### 7.1 Principes communs

- **REST + JSON**, contrat **OpenAPI 3.1** généré par FastAPI et versionné dans `contracts/openapi-private.json` et `contracts/openapi-public.json` (le CI échoue si le contrat change sans mise à jour du fichier : test `test_openapi_snapshot`).
- Préfixes : API privée `/api/v1`, API publique `/public/v1`, moissonnage `/oai`.
- Authentification : `Authorization: Bearer <jwt>` ; organisation active `X-Organization-Id: <uuid>` (obligatoire sur toutes les routes d'organisation).
- **Idempotence** : toute requête `POST` qui crée ou fait une action accepte `Idempotency-Key` (obligatoire pour la synchronisation hors connexion et pour `archive`, `seal`, `authorize`). Même clé + même corps → même réponse ; même clé + corps différent → `409`.
- **Concurrence optimiste** : les ressources modifiables renvoient `ETag` (version) ; `PATCH` exige `If-Match`, sinon `428` ; version obsolète → `412`.
- **Actions métier** : verbes explicites sous forme de sous-ressource `POST /pages/{id}/archive`, `POST /documents/{id}/seal` (jamais un `PATCH state=archived`).
- **Pagination** par curseur : `?limit=50&cursor=<opaque>` → `{ "items": [...], "next_cursor": "..." | null }`.
- **Erreurs** au format RFC 9457 `application/problem+json` :

```json
{
  "type": "https://kimoko.example/problems/page-sealed",
  "title": "La page est archivée et ne peut plus être modifiée",
  "status": 409,
  "code": "PAGE_SEALED",
  "detail": "La page 12 du document « Mouyondzi » a été archivée le 23/11/2026.",
  "instance": "/api/v1/pages/0193…",
  "errors": []
}
```

Codes d'erreur métier (constantes dans `core/errors.py`) : `PAGE_SEALED`, `DOCUMENT_SEALED`, `ARCHIVE_PRECHECK_FAILED`, `ARCHIVE_TOKEN_INVALID`, `ARCHIVE_TOKEN_STALE` (le brouillon a changé depuis l'aperçu), `DRAFT_PAGES_REMAIN` (scellement impossible), `SCOPE_NOT_ARCHIVED`, `PUBLICATION_INVALID_TRANSITION`, `CONSENT_REQUIRED`, `SACRED_NOT_PUBLISHABLE`, `VALIDATION_TRANSITION_FORBIDDEN`, `AI_CANNOT_VALIDATE`, `QUOTA_EXCEEDED`, `UPLOAD_HASH_MISMATCH`, `UNSUPPORTED_MEDIA_TYPE`, `NOT_FOUND` (utilisé aussi pour « non autorisé » afin de ne pas révéler l'existence, §5.6).

- **Dates** : ISO 8601 UTC dans l'API ; affichage dans le fuseau de l'utilisateur côté client.
- **Identifiants** : UUIDv7 en chaîne.

### 7.2 API privée — catalogue des endpoints (phase 1)

#### Session et organisations

| Méthode | Chemin | Permission | Description |
|---|---|---|---|
| GET | `/api/v1/me` | authentifié | Profil, adhésions, rôles par organisation, organisation par défaut |
| GET | `/api/v1/organizations/{org_id}` | membre | Détails de l'organisation |
| PATCH | `/api/v1/organizations/{org_id}` | `org_admin` | Paramètres (`settings`), profil public |
| GET | `/api/v1/organizations/{org_id}/members` | `org.members.manage` | Liste des membres |
| POST | `/api/v1/organizations/{org_id}/invitations` | `org.members.manage` | Invite (e-mail, rôles) → lien Keycloak |
| PUT | `/api/v1/organizations/{org_id}/members/{user_id}/roles` | `org.members.manage` | Remplace les rôles |
| DELETE | `/api/v1/organizations/{org_id}/members/{user_id}` | `org.members.manage` | Révoque l'adhésion |

#### Documents

| Méthode | Chemin | Permission | Description |
|---|---|---|---|
| GET | `/api/v1/documents?mine=true&state=&q=` | `document.read` | « Mes documents » et documents de l'organisation |
| POST | `/api/v1/documents` | `document.create` | Crée un document (P1) |
| GET | `/api/v1/documents/{id}` | `document.read` | Détail + compteurs (pages archivées, brouillons) |
| PATCH | `/api/v1/documents/{id}` | auteur, non scellé | Titre, description, catégorie (les métadonnées du document ne font pas partie des pages scellées) |
| POST | `/api/v1/documents/{id}/seal` | `document.seal` | Scelle le document (P6) — corps : `{ "confirmation": "SCELLER <slug>" }` |
| GET | `/api/v1/documents/{id}/members` | auteur | Contributeurs invités |
| POST | `/api/v1/documents/{id}/members` | `document.invite` | Invite un contributeur |
| DELETE | `/api/v1/documents/{id}/members/{user_id}` | `document.invite` | Retire un contributeur |
| GET | `/api/v1/documents/{id}/timeline` | `document.read` | Pages archivées datées, triées chronologiquement |
| POST | `/api/v1/documents/{id}/exports` | auteur, archiviste | Export autonome (ZIP BagIt : fichiers, manifestes, métadonnées Dublin Core/PREMIS) |
| GET | `/api/v1/documents/{id}/audit` | `audit.read` | Journal du document |

#### Pages et blocs

| Méthode | Chemin | Permission | Description |
|---|---|---|---|
| GET | `/api/v1/documents/{id}/pages?state=` | `document.read` | Pages (archivées par numéro, puis brouillons par position) |
| POST | `/api/v1/documents/{id}/pages` | `page.draft.write` | Ajoute une page en construction à la fin (P2) |
| GET | `/api/v1/pages/{id}` | `document.read` | Page + blocs + sources + consentements + scellement |
| PATCH | `/api/v1/pages/{id}` | `page.draft.write`, draft | Titre, date, précision, `author_label`, `section_label`, `unsourced_accepted` |
| DELETE | `/api/v1/pages/{id}` | `page.draft.write`, draft | Supprime un brouillon (jamais une page archivée) |
| POST | `/api/v1/documents/{id}/pages:reorder` | `page.draft.write` | `{ "draft_page_ids": [...] }` (H-07) |
| POST | `/api/v1/pages/{id}/blocks` | `page.draft.write`, draft | Ajoute un bloc |
| PATCH | `/api/v1/blocks/{id}` | `page.draft.write`, draft | Modifie un bloc (contenu, légende, statut, sensibilité) |
| DELETE | `/api/v1/blocks/{id}` | `page.draft.write`, draft | Supprime un bloc |
| POST | `/api/v1/pages/{id}/blocks:reorder` | `page.draft.write`, draft | Ordre des blocs |
| POST | `/api/v1/blocks/{id}/sources` | draft | Lie une source (existante ou nouvelle) |
| DELETE | `/api/v1/blocks/{id}/sources/{source_id}` | draft | Délie |
| POST | `/api/v1/blocks/{id}/status` | voir H-01 | Change statut / niveau de validation (avec `reason`) — fonctionne aussi après archivage |
| POST | `/api/v1/pages/{id}/archive:preview` | `page.archive` | Contrôles R5 + aperçu PDF/A + `archive_token` |
| POST | `/api/v1/pages/{id}/archive` | `page.archive` | Archive (scelle) la page (P3) |
| POST | `/api/v1/documents/{id}/pages:archive` | `page.archive` | Archivage groupé (H-07) : `{ "items": [{"page_id", "archive_token"}] }` |
| POST | `/api/v1/pages/{id}/errata` | `page.draft.write` | Crée une page d'erratum en fin de document liée à la page (P7) |
| GET | `/api/v1/pages/{id}/files/{file_id}:download-url` | `document.read` | URL présignée (60 s), journalisée `FILE_ACCESSED` pour les originaux |
| GET | `/api/v1/pages/{id}/seal` | `document.read` | Manifeste, empreinte, vérification d'intégrité à la demande |
| POST | `/api/v1/pages/{id}/withdrawal-requests` | `page.withdraw.request` | Demande de retrait (H-02) |
| POST | `/api/v1/withdrawal-requests/{id}/approve` | `page.withdraw.approve` | Approbation (2 approbateurs distincts) ; exécution quand les deux sont présents |

#### Téléversement

| Méthode | Chemin | Description |
|---|---|---|
| POST | `/api/v1/uploads` | `{ "filename", "media_type", "size_bytes", "sha256", "purpose": "block_file"|"import"|"consent_proof" }` → `{ "upload_id", "parts": [{"part_number","url"}], "part_size" }` (multipart S3 présigné, parts de 5 Mio) |
| POST | `/api/v1/uploads/{id}/complete` | `{ "parts": [{"part_number","etag"}] }` → vérification taille + SHA-256 + type réel + antivirus (asynchrone) → `{ "file_id", "scan_state" }` |
| GET | `/api/v1/uploads/{id}` | État (`pending`, `scanning`, `clean`, `infected`, `hash_mismatch`) |

#### Import (R10–R13)

| Méthode | Chemin | Description |
|---|---|---|
| POST | `/api/v1/imports` | `{ "file_id", "document": {"title", "description"} | "document_id" }` → crée le document (`origin=import`) ou ajoute à un document existant non scellé (R13), lance la conversion |
| GET | `/api/v1/imports/{id}` | État, nombre de pages, erreurs |
| GET | `/api/v1/imports/{id}/pages` | Aperçus page par page |
| POST | `/api/v1/imports/{id}/pages/{index}:review` | Marque une page comme vérifiée |
| POST | `/api/v1/imports/{id}/accept` | Toutes les pages vérifiées → crée et archive les pages (R12) |
| POST | `/api/v1/imports/{id}/reject` | Abandonne (l'original reste dans `working` puis est purgé après 30 jours) |

#### Sources, consentements

| Méthode | Chemin | Description |
|---|---|---|
| GET/POST | `/api/v1/sources` | Recherche / crée une source (référence, type proposé, lien vers page archivée) |
| POST | `/api/v1/sources/{id}/confirm-type` | `archivist` confirme le type ✅ |
| GET | `/api/v1/sources/{id}/export?format=ris|bibtex|csl-json` | Export bibliographique |
| POST | `/api/v1/consents` | Enregistre un consentement (page ou bloc), avec preuve éventuelle |
| POST | `/api/v1/consents/{id}/revoke` | Révoque → déclenche le retrait des publications concernées |

#### Recherche privée (P10)

| Méthode | Chemin | Description |
|---|---|---|
| GET | `/api/v1/search?q=&document_id=&from=&to=&type=&state=archived|draft|all&limit=&cursor=` | Plein texte sur les pages accessibles (ses brouillons + archivé de l'organisation selon droits) |

Contrat de réponse :

```json
{
  "items": [{
    "page_id": "0193…", "document": {"id": "…", "title": "Mouyondzi"},
    "page_number": 12, "page_state": "archived", "page_title": "Le marché de 1958",
    "snippet": "… le <mark>marché</mark> se tenait chaque samedi …",
    "highlights": [{"block_id": "…", "word_start": 118, "word_end": 119}],
    "score": 0.83, "citation": "Mouyondzi, page 12, archivée le 23/11/2026"
  }],
  "next_cursor": null,
  "total_estimate": 37
}
```

#### Publication

| Méthode | Chemin | Description |
|---|---|---|
| POST | `/api/v1/publication-requests` | Crée une demande (P5) — voir contrat ci-dessous |
| GET | `/api/v1/publication-requests?document_id=&state=` | Liste |
| GET | `/api/v1/publication-requests/{id}` | Détail + dernier résultat de contrôles |
| PATCH | `/api/v1/publication-requests/{id}` | Modifie le périmètre tant que `draft` |
| POST | `/api/v1/publication-requests/{id}/submit` | `draft → awaiting_authorization` |
| POST | `/api/v1/publication-requests/{id}/authorize` | `{ "declaration_version": "2026-11", "declaration_accepted": true }` |
| POST | `/api/v1/publication-requests/{id}/recheck` | Relance les contrôles après correction |
| POST | `/api/v1/publication-check-results/{id}/override` | Décision humaine sur un résultat `uncertain` (jamais sur `failed` bloquant) |
| POST | `/api/v1/publication-requests/{id}/cancel` | Annule |
| GET | `/api/v1/publications?document_id=` | Publications effectives |
| POST | `/api/v1/publications/{id}/withdraw` | Retrait (raison obligatoire) |
| POST | `/api/v1/publications/{id}/suspend` / `resume` | Suspension (modération) |
| PATCH | `/api/v1/publications/{id}` | Date d'expiration, conditions de téléchargement, `include_future_pages` |
| GET | `/api/v1/publications/{id}/history` | Historique |
| GET | `/api/v1/publication-reports` | Signalements reçus (H-12) ; `POST /{id}/resolve` |

Contrat `POST /api/v1/publication-requests` :

```json
// Requête
{
  "document_id": "0193…",
  "scope": [
    {"type": "document"},
    {"type": "page", "page_id": "0193…", "excluded": true},
    {"type": "block", "block_id": "0193…", "excluded": true}
  ],
  "include_future_pages": true,
  "public_title": "Mouyondzi — mémoire du village",
  "public_description": "…",
  "license": "CC-BY-NC-4.0",
  "download_terms": "view_only",
  "expires_at": null
}
// Réponse 201
{
  "id": "0193…", "state": "draft",
  "resolved_scope": {"pages": [{"page_id": "…", "number": 1, "blocks": "all"}, {"page_id": "…", "number": 2, "blocks": ["…"]}]},
  "warnings": [{"code": "UNSOURCED_BLOCKS", "count": 4}]
}
```

Règles : chaque `page_id`/`block_id` doit appartenir au document et à une page `archived` (sinon `422 SCOPE_NOT_ARCHIVED`) ; un périmètre `document` résout toutes les pages archivées actuelles (et futures si `include_future_pages`).

#### Administration et supervision

| Méthode | Chemin | Permission | Description |
|---|---|---|---|
| GET | `/api/v1/audit?object_type=&object_id=&operation=&from=&to=` | `audit.read` | Journal de l'organisation |
| POST | `/api/v1/audit:verify` | `org_admin` | Vérifie la chaîne et renvoie le rapport |
| GET | `/api/v1/admin/fixity-reports` | `archivist`, `org_admin` | Rapports de vérification d'intégrité |
| GET | `/api/v1/admin/processing-register` / `PUT` | `org_admin` | Registre des traitements |
| GET/PUT | `/api/v1/platform/policies` | `central_supervisor` | Règles de contrôle globales |
| GET | `/api/v1/platform/anomalies` | `central_supervisor` | Anomalies agrégées (contrôles échoués, signalements) **sans contenu** |

#### Synchronisation hors connexion (P11)

| Méthode | Chemin | Description |
|---|---|---|
| POST | `/api/v1/sync/drafts` | Lot d'opérations idempotentes `[{ "op_id", "type": "create_page"|"update_page"|"create_block"|"update_block"|"delete_block", "client_id", "base_version", "payload" }]` → résultat par opération (`applied`, `conflict` + version serveur, `rejected` + raison). Les identifiants sont générés côté client (UUIDv7) pour permettre la création hors ligne. |

### 7.3 Contrats détaillés des actions critiques

#### `POST /api/v1/pages/{id}/archive:preview`

```json
// Réponse 200
{
  "page_id": "0193…",
  "next_number": 12,
  "checks": [
    {"code": "title_present", "outcome": "passed"},
    {"code": "date_or_undated", "outcome": "passed"},
    {"code": "author_present", "outcome": "passed"},
    {"code": "source_or_unsourced_accepted", "outcome": "failed",
     "message": "2 blocs n'ont pas de source. Ajoutez une source ou acceptez « Non sourcé »."},
    {"code": "rights_and_consents", "outcome": "passed"},
    {"code": "files_clean", "outcome": "passed"},
    {"code": "pdfa_valid", "outcome": "passed"}
  ],
  "can_archive": false,
  "preview": {"pdf_url": "https://…(présignée 10 min)", "sha256": "…"},
  "archive_token": null,
  "warning_text": "Cette page deviendra définitive : elle ne pourra plus être modifiée ni supprimée."
}
```

`archive_token` n'est émis que si `can_archive = true`. C'est un jeton signé (HMAC) contenant `page_id`, `draft_hash`, `preview_sha256`, `exp` (15 min).

#### `POST /api/v1/pages/{id}/archive`

```json
// Requête (Idempotency-Key obligatoire)
{ "archive_token": "eyJ…", "confirm": true }
// Réponse 200
{
  "page_id": "0193…", "state": "archived", "number": 12,
  "sealed_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
  "archived_at": "2026-11-23T10:14:03.512345Z",
  "archived_by": {"id": "…", "display_name": "…"},
  "citation": "Mouyondzi, page 12, archivée le 23/11/2026",
  "document_state": "archived"
}
```

Erreurs : `409 ARCHIVE_TOKEN_STALE` (brouillon modifié après l'aperçu), `409 PAGE_SEALED` (déjà archivée — avec la même `Idempotency-Key`, renvoie la réponse initiale 200), `409 DOCUMENT_SEALED`.

#### `POST /api/v1/documents/{id}/seal`

```json
// Requête
{ "confirmation": "SCELLER mouyondzi" }
// 409 si brouillons restants
{ "code": "DRAFT_PAGES_REMAIN", "status": 409, "title": "…", "draft_page_ids": ["…", "…"] }
// 200
{ "id": "…", "state": "sealed", "sealed_at": "…", "sealed_by": {…}, "page_count": 143 }
```

### 7.4 API publique (`/public/v1`, lecture seule, sans authentification)

Servie par le service `public-api`, qui ne lit que `kimoko_public` et le bucket `public`.

| Méthode | Chemin | Description |
|---|---|---|
| GET | `/public/v1/organizations` | Organisations ayant au moins une publication |
| GET | `/public/v1/organizations/{slug}` | Page de présentation |
| GET | `/public/v1/publications?org=&type=&category=&from=&to=&q=&cursor=` | Catalogue |
| GET | `/public/v1/publications/{org_slug}/{slug}` | Publication (métadonnées, nombre de pages, conditions) |
| GET | `/public/v1/publications/{org_slug}/{slug}/pages?order=number|chronology` | Liste des pages publiques (P8) |
| GET | `/public/v1/publications/{org_slug}/{slug}/pages/{number}` | Page publique : blocs autorisés, statut/origine/validation, « Non sourcé », sources, citation, renvoi erratum, mention de retrait |
| GET | `/public/v1/publications/{org_slug}/{slug}/pages/{number}/files/{kind}` | Redirection vers la copie publique (`light_copy`, `thumbnail`, `public_copy` si téléchargement autorisé) |
| GET | `/public/v1/search?q=&org=&type=&category=&from=&to=&cursor=` | Recherche publique multi-organisations (P9) |
| GET | `/public/v1/cite/{org_slug}/{slug}/{number}?format=text|ris|bibtex|csl-json` | Citation stable |
| POST | `/public/v1/reports` | Signalement (limité en débit, captcha léger côté portail) |
| GET | `/oai?verb=Identify|ListMetadataFormats|ListSets|ListIdentifiers|ListRecords|GetRecord` | OAI-PMH 2.0, `oai_dc` (Dublin Core) ; sets = organisations ; un enregistrement = une publication ; les retraits sont exposés comme enregistrements supprimés (`deletedRecord=persistent`) |

Réponse type de `GET …/pages/{number}` :

```json
{
  "publication": {"org": {"slug": "labo-histoire-mouyondzi", "name": "Laboratoire …"}, "slug": "mouyondzi", "title": "Mouyondzi — mémoire du village"},
  "number": 12, "title": "Le marché de 1958",
  "date": {"start": "1958-01-01", "end": "1958-12-31", "precision": "year", "label": "1958"},
  "archived_at": "2026-11-23T10:14:03Z",
  "citation": "Mouyondzi, page 12, archivée le 23/11/2026",
  "permalink": "https://portail.example/p/labo-histoire-mouyondzi/mouyondzi/12",
  "blocks": [
    {"position": 1, "type": "text", "html": "<p>…</p>",
     "status": "documented_fact", "origin": "human", "validation_level": "validated",
     "validated_by": "…", "validated_at": "…", "unsourced": false,
     "sources": [{"type": "oral_source", "type_label": "Source orale", "reference": "Entretien avec …, 2025"}],
     "attribution_labels": [{"scheme": "local-contexts", "code": "TK-A", "label": "Attribution TK"}]},
    {"position": 2, "type": "image", "media": {"light": "…/files/light_copy", "thumbnail": "…"}, "caption": "…", "unsourced": true, "sources": []}
  ],
  "erratum": null,
  "withdrawn_notice": null,
  "download_allowed": false
}
```

Note : les numéros de pages publiques sont les numéros définitifs du document ; si les pages 3 et 7 ne sont pas publiées, la liste publique saute ces numéros (la citation reste stable et identique à la citation privée).

### 7.5 API phase 2 (aperçu, noms fixés)

| Domaine | Endpoints |
|---|---|
| Passages et relations | `GET /api/v1/passages/{id}`, `GET /api/v1/passages/{id}/relations`, `POST /api/v1/passage-relations`, `POST /api/v1/passage-relations/{id}/validate` |
| Patrimoine de connaissances | `GET /api/v1/entities?kind=&q=`, `GET /api/v1/entities/{id}/sheet`, `POST /api/v1/entities/{id}/validate`, `POST /api/v1/entities:merge`, `GET /api/v1/graph?entity_id=&depth=` |
| Recherche par le sens | `GET /api/v1/search?mode=semantic|hybrid` |
| Immersion | `POST /api/v1/immersions`, `GET/PATCH /api/v1/immersions/{id}`, `PUT /api/v1/immersions/{id}/configuration`, `POST /api/v1/immersions/{id}/explore`, `GET /api/v1/immersions/{id}/excerpts`, `PATCH /api/v1/immersions/{id}/excerpts/{excerpt_id}` (épingler, exclure, regrouper), `POST /api/v1/immersions/{id}/dialogue` (flux SSE), `POST /api/v1/immersions/{id}/other-side`, `POST /api/v1/immersions/{id}/deliverables`, `POST /api/v1/immersions/{id}/pause` / `resume` |
| Idées | `POST /api/v1/ideas`, `PATCH /api/v1/ideas/{id}`, `POST /api/v1/ideas/{id}/advance` (étape suivante), `POST /api/v1/ideas/{id}/votes`, `POST /api/v1/ideas/{id}/share` |
| Public | `GET /public/v1/entities/{id}/sheet` (fiche fondée uniquement sur pages publiées), `POST /public/v1/immersions` (visiteur, H-05) |

---

## 8. Conception des modules

Pour chaque module : responsabilité, machine à états, services, tâches asynchrones, règles et points d'attention.

### 8.1 `core` — socle transverse

| Composant | Rôle |
|---|---|
| `core.config` | Paramètres (Pydantic Settings), lecture des secrets `*_FILE` |
| `core.db` | Moteur SQLAlchemy asynchrone (`asyncpg`), `UnitOfWork` (une transaction par requête ou par tâche), fixe `app.current_org_id` / `app.current_user_id` |
| `core.tenancy` | `TenantContext` (organisation, utilisateur, rôles) injecté par dépendance FastAPI ; erreur si absent |
| `core.security` | Validation JWT, `AccessPolicy`, décorateurs de permissions, signature des jetons d'action (HMAC) |
| `core.audit` | `AuditLog.append(op, obj, details)` — même transaction, chaînage, verrou consultatif |
| `core.events` | Événements de domaine (dataclasses), `Outbox.add(event)`, dispatcher (tâche Procrastinate périodique toutes les 2 s + `LISTEN/NOTIFY`) |
| `core.hashing` | SHA-256 en flux, JSON canonique (RFC 8785) |
| `core.ids` | UUIDv7 |
| `core.errors` | Exceptions métier → `problem+json` |
| `core.clock` | Horloge injectable (tests déterministes) |
| `core.i18n` | Messages d'erreur et libellés en français (catalogue gettext) |

### 8.2 `identity` — utilisateurs, organisations, rôles

- Provisionnement « juste à temps » : au premier appel avec un JWT valide, création de `app_user` (lien `keycloak_sub`). Si l'utilisateur n'a aucune adhésion, adhésion à l'organisation principale avec le rôle `visitor` ✅.
- Invitations : création d'un utilisateur Keycloak (API d'administration Keycloak) + e-mail d'action requise ; à l'acceptation, adhésion avec les rôles prévus.
- Commande d'amorçage `kimoko bootstrap --main-org-slug … --admin-email …` : crée l'organisation principale, les rôles, les règles de contrôle globales, le premier `org_admin` et `platform_operator`.

### 8.3 `storage` — fichiers, empreintes, chiffrement, intégrité

Services :
- `ObjectStore` (interface) avec `S3ObjectStore` (MinIO) : `put_stream`, `get_stream`, `presign_get`, `presign_multipart`, `copy`, `set_retention`.
- `Envelope` : `encrypt_stream(dek)`, `decrypt_stream(dek)` (AES-256-GCM par segments de 64 Kio, format de conteneur documenté dans `docs/storage-format.md` pour l'export et la restauration hors plateforme).
- `KeyProvider` (interface) : `OpenBaoKeyProvider`, `LocalKeyProvider` (dev/pilote) : `generate_dek(org) -> (dek, wrapped)`, `unwrap(org, wrapped)`, `shred(page)`.
- `FixityService` : tâche planifiée `storage.fixity_sweep` qui vérifie chaque jour une fraction des objets `archive` (objectif : 100 % vérifiés tous les 30 jours) **sur chaque copie** (principale, réplique) ; résultat dans `fixity_check` (table : `file_object_id`, `copy_location`, `checked_at`, `outcome`, `observed_sha256`) ; échec → alerte + journal `FIXITY_FAILED` + restauration depuis une copie saine.
- `ReplicationMonitor` : vérifie le retard de réplication MinIO et la dernière sauvegarde restic.

Règle : un objet du bucket `archive` est écrit **une seule fois**, à l'archivage, avec rétention Object Lock. L'API ne possède pas le droit `s3:BypassGovernanceRetention` ; seul l'effacement cryptographique (H-02) rend un contenu illisible.

### 8.4 `documents` — documents, pages et blocs en construction

Machine à états de la page :

```mermaid
stateDiagram-v2
  [*] --> draft : créer (fin de document)
  draft --> draft : modifier / réordonner
  draft --> [*] : supprimer (brouillon)
  draft --> archived : archiver (R2) — irréversible
  archived --> withdrawn : retrait exceptionnel (H-02, double validation)
  withdrawn --> [*]
```

Machine à états du document (dérivée, R8) :

```mermaid
stateDiagram-v2
  [*] --> in_construction
  in_construction --> archived : 1re page archivée
  archived --> sealed : sceller (aucun brouillon restant)
  sealed --> [*]
```

Règles d'implémentation :
- Ajout de page : `draft_position = max(draft_position) + 1` ; jamais d'insertion avant une page archivée (R7).
- Édition d'un brouillon : autorisée à l'auteur et aux contributeurs invités ; verrou optimiste (`ETag`). Pas de collaboration temps réel en phase 1 (deux éditeurs simultanés → `412` au second, l'interface propose de recharger).
- Un bloc texte stocke le JSON ProseMirror (`text_content`) et son texte brut (`text_plain`), recalculé côté serveur (jamais confié au client).
- Blocs image/PDF/audio : `file_id` doit référencer un `file_object` `clean` du bucket `working` appartenant à l'organisation.
- Sensibilité par bloc (`sensitivity`) choisie par l'auteur : `identifiable_person` et `community_knowledge` exigent un consentement avant archivage (R5) ; `sacred` : archivage autorisé seulement « à la demande de la communauté » (case à cocher + consentement `community_fpic` avec scope `archive_only`) et publication impossible (INV-12).

### 8.5 `archiving` — scellement, import, erratum, retrait, scellement du document

#### Service `PageArchiveService.preview(page_id)`
1. Charge la page `draft` + blocs + sources + consentements.
2. Exécute les **contrôles R5** (liste fixe, `archiving/domain/prechecks.py`) : `title_present`, `date_or_undated`, `author_present`, `source_or_unsourced_accepted`, `rights_and_consents` (voir 8.4), `files_clean` (antivirus OK, types autorisés), `at_least_one_block`.
3. Génère la **représentation archivable** :
   - page composée uniquement de **texte** (et éventuellement d'images) → HTML de rendu (gabarit `archiving/templates/page.html`, polices embarquées libres) → **WeasyPrint** en PDF/A-3b, images incorporées ;
   - page contenant **un seul bloc image** → l'image d'origine (TIFF/JPEG) est la représentation archivable, plus un PDF/A d'enveloppe ;
   - page avec **PDF** → le PDF est converti en PDF/A (OCRmyPDF `--output-type pdfa-3 --skip-text`) et joint au PDF/A de la page (PDF/A-3 permet les pièces jointes) ;
   - **audio** → fichier FLAC conservé comme fichier de bloc ; le PDF/A de la page porte la légende, la durée et l'empreinte du fichier audio.
4. Valide le PDF/A avec **veraPDF** (`pdfa_valid`).
5. Calcule `draft_hash` = SHA-256 du JSON canonique du brouillon (métadonnées + blocs + empreintes des fichiers) et émet `archive_token`.

#### Service `PageArchiveService.archive(page_id, token)`
Dans **une transaction** :
1. `SELECT … FOR UPDATE` sur le document (sérialise les archivages concurrents) ; vérifie non scellé.
2. Vérifie le jeton (signature, expiration, `draft_hash` toujours identique).
3. Génère la DEK de la page (`page_key`).
4. Copie chiffrée (DEK de page) de chaque fichier de bloc et de la représentation archivable vers `archive` (clé adressée par contenu), pose la rétention Object Lock. *Les écritures S3 précèdent le COMMIT ; en cas d'échec de transaction, les objets orphelins sont détectés et purgés par la tâche `storage.orphan_sweep` (objets `archive` sans `file_object` après 24 h — seule suppression permise, par un compte de service dédié ayant le droit de contournement, et seulement pour des objets jamais référencés).*
5. Construit le manifeste (§6.6), le dépose, calcule `sealed_hash`.
6. `page.number = document.next_page_number`, `document.next_page_number += 1`, `state='archived'`, `archived_at`, `archived_by`, `draft_position=NULL`.
7. Insère `page_seal`, `audit_log(PAGE_ARCHIVED)`, `outbox(PageArchived)`.
8. COMMIT.

Après COMMIT (tâches) : `ingestion.recognize_page` (OCR/transcription), `ingestion.derivatives` (miniatures, versions légères), `publication.on_page_archived` (H-03), phase 2 : `knowledge.segment_page`, `knowledge.extract_entities`, `knowledge.embed_passages`.

#### Service `DocumentSealService.seal(document_id, confirmation)`
Vérifie `confirmation == "SCELLER " + slug`, l'absence de brouillons (sinon `DRAFT_PAGES_REMAIN` avec la liste), le droit (`author` ou `org_admin` pour fonds institutionnel), puis `sealed_at`, `sealed_by`, `state='sealed'`, journal `DOCUMENT_SEALED`, outbox `DocumentSealed` (le publisher retire l'option « pages futures » des publications du document).

#### Service `ImportService`
```mermaid
stateDiagram-v2
  [*] --> uploaded
  uploaded --> scanning : antivirus
  scanning --> failed : infecté / type interdit
  scanning --> converting
  converting --> awaiting_review : conversion OK (PDF/A + aperçus par page)
  converting --> failed : erreur de conversion
  awaiting_review --> accepted : toutes les pages vérifiées + acceptation
  awaiting_review --> rejected : abandon
  accepted --> [*]
```
Conversion (`ingestion` worker, conteneur sans réseau) :
- Word/Excel/PowerPoint/ODF → `soffice --headless --convert-to pdf` → OCRmyPDF (`--output-type pdfa-3 --skip-text --sidecar`) ;
- PDF → OCRmyPDF (`--skip-text` si texte natif, sinon OCR complet) ;
- Image unique ou lot d'images (ZIP) → une page par image ; image conservée telle quelle (TIFF/JPEG) + PDF/A d'enveloppe ; OCR Tesseract → hOCR ;
- découpe en pages (`qpdf --split-pages`), une représentation archivable par page, miniature par page.
- `conversion_engine` enregistre les versions exactes des outils.
À l'acceptation : pour chaque page, création d'une `page` (un bloc `pdf` ou `image` référençant la représentation de la page) puis archivage via la même méthode interne que `archive` (sans jeton, la revue page par page tenant lieu d'aperçu), dans l'ordre des pages. L'original est copié dans `archive` avec son empreinte (R12) et lié à `imported_file`.

#### Service `ErratumService.create(page_id)`
Crée une page `draft` en fin de document avec `corrects_page_id` ; l'affichage de la page corrigée calcule le renvoi (« Un erratum existe : voir page 57 ») à partir des pages archivées dont `corrects_page_id` pointe vers elle.

#### Service `PageWithdrawalService` (H-02)
Demande → deux approbations distinctes (`org_admin` + `archivist`, différents du demandeur si possible) → exécution : `page.state='withdrawn'`, outbox `PageWithdrawn` (le publisher remplace la page publique par la mention de retrait), quarantaine (lecture réservée aux approbateurs) ; si `crypto_shred=true`, suppression de `page_key.wrapped_dek` + journal `PAGE_CRYPTO_SHREDDED`. Le numéro reste réservé et la mention publique reste visible.

### 8.6 `ingestion` — OCR, transcription, dérivés

| Tâche | Entrée | Sortie | Notes |
|---|---|---|---|
| `ingestion.scan_upload` | fichier `working` | `scan_state` | ClamAV `INSTREAM`, vérification type réel |
| `ingestion.convert_import` | `imported_file` | représentations par page | voir 8.5 |
| `ingestion.recognize_page` | page archivée | `page_text` par bloc + fichier de positions | Texte saisi : `engine='native-text'`, positions = index des mots. Image/PDF : Tesseract (hOCR → JSON normalisé `{words:[{i,text,bbox,conf}]}`). Audio : faster-whisper avec `word_timestamps=True` → `{words:[{i,text,start,end,prob}]}`. |
| `ingestion.derivatives` | page archivée | miniature (WebP 320 px), version légère (WebP/AVIF 1600 px, PDF compressé, audio Opus 48 kbps) | bucket `derivatives` |
| `ingestion.rerun_ocr` | page(s) + nouveau moteur | nouvelle ligne `page_text` (`is_current=true`), l'ancienne passe `false` | ne touche jamais la page scellée (§2.7) |

Toutes les tâches sont **idempotentes** (clé = `page_id + engine + engine_version`) et **rejouables**. Score de qualité OCR (confiance moyenne) stocké pour la « file de reprise » (risque Qualité des données).

### 8.7 `search` — recherche (phase 1 : plein texte privé)

- Interface `SearchBackend` : `search(query, filters, viewer) -> SearchResults`. Implémentation phase 1 : `PostgresFtsBackend` sur `page_text.search_vector` (pages archivées). Les brouillons de l'utilisateur, peu nombreux, sont cherchés directement sur `block.text_plain` avec `pg_trgm` (pas d'index dédié).
- **Filtre de droits avant classement** (R21) : la requête SQL joint `page`/`document` avec la condition d'accès produite par `AccessPolicy.filter_query('document.read')` ; jamais de post-filtrage d'une liste déjà classée (risque de fuite par compteur).
- Requête : `websearch_to_tsquery('app.french_unaccent', q)` ; classement `ts_rank_cd` + bonus titre ; extrait `ts_headline` ; positions de mots → surlignage dans la visionneuse.
- Recherche dans les scans ✅ grâce à l'OCR.
- Phase 2 : `HybridBackend` = FTS + pgvector (fusion RRF), sur `passage`. Phase ≥ 3 si besoin : `OpenSearchBackend`.
- La recherche publique est servie par `public-api` sur `pub.search_entry` (même algorithme, autre base).

### 8.8 `publication` — demandes, contrôles, copie publique, portail

Machine à états de la demande :

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> awaiting_authorization : soumettre
  draft --> cancelled
  awaiting_authorization --> authorized : autoriser (déclaration acceptée)
  awaiting_authorization --> cancelled
  authorized --> checking : campagne de contrôles
  checking --> needs_correction : bloquant failed / uncertain
  checking --> rejected : règle « rejet définitif » (ex. sacré, virus)
  checking --> ready : tous bloquants passed
  needs_correction --> checking : recheck / override humain d'un uncertain
  ready --> published : copie publique générée et indexée
  published --> suspended : modération
  suspended --> published : reprise
  published --> withdrawn : retrait
  published --> expired : date d'expiration
  suspended --> withdrawn
```

#### Règles de contrôle (phase 1) — `publication/checks/`

Chaque règle est une classe `PublicationCheck` (`code`, `version`, `family`, `severity`, `run(context) -> list[CheckResult]`). Registre déclaratif ; la table `publication_policy` active/paramètre.

| Code | Famille | Gravité | Ce qu'elle vérifie | Outil |
|---|---|---|---|---|
| `integrity.archived` | intégrité | bloquant | Toutes les pages du périmètre sont `archived` | SQL |
| `integrity.hash` | intégrité | bloquant | Empreintes des fichiers archivés recalculées = `file_object.sha256` ; manifeste = `sealed_hash` | `core.hashing` |
| `scope.exact` | périmètre | bloquant | Le contenu généré correspond exactement au périmètre autorisé (liste de blocs) ; aucun bloc exclu présent | comparaison des listes |
| `security.antivirus` | sécurité | bloquant (rejet) | Fichiers publics analysés | ClamAV |
| `security.formats` | sécurité | bloquant | Formats autorisés ; pas de JavaScript/actions dans les PDF, pas de macros | qpdf, `pdfid`-like |
| `privacy.pii` | confidentialité | bloquant si confiance élevée, `uncertain` sinon | Données personnelles, numéros d'identité, téléphones, e-mails, IBAN | Presidio + regex pays |
| `privacy.signatures` | confidentialité | avertissement | Signature manuscrite détectée sur image (phase 2, modèle de détection) ; phase 1 : `skipped` (= non succès → apparaît comme à vérifier si la règle est bloquante) | — |
| `hidden_metadata.strip` | métadonnées cachées | bloquant | Copie publique sans EXIF/XMP/commentaires/annotations/pièces jointes (sauf autorisées) | exiftool, mat2, qpdf |
| `quality.legibility` | qualité | avertissement | Score OCR minimal, pages vides, erreurs de conversion | `page_text.quality_score` |
| `identification.org_rights` | identification | bloquant | Organisation émettrice, licence / droits de diffusion renseignés | SQL |
| `consent.required` | consentements | bloquant | Consentement `archive_and_publish` valide (non révoqué, non expiré) pour chaque bloc/page `identifiable_person` ; preuve pour `community_knowledge` (H-11) | SQL |
| `consent.sacred` | consentements | bloquant (rejet) | Aucun bloc `sacred` ou `restricted` dans le périmètre (INV-12) | SQL |
| `consent.living_person_sheet` | consentements | bloquant | (phase 2) aucune fiche de personne vivante sans consentement | SQL |
| `sources.unsourced` | sources | info | Repère les blocs sans source → `is_unsourced=true` dans la copie publique | SQL |

#### Génération de la copie publique (`publication.generate_public_copy`)
- **Page entière publiée** et page sans bloc sensible : réutilise le fichier archivé (R16) — déchiffré, **nettoyé de ses métadonnées cachées** et recopié dans le bucket `public` (la « réutilisation » porte sur le contenu, pas sur l'objet chiffré privé) ; `reused_archival_file=true`.
- **Publication partielle (blocs)** : rendu d'une nouvelle page PDF/A publique à partir des seuls blocs autorisés (même gabarit que l'archivage, mention « Extrait — blocs publiés »), + texte public limité à ces blocs (OCR filtré par bloc), + positions de mots filtrées.
- Générée **une seule fois** par page (la page archivée ne change plus) ; régénération uniquement si la règle de nettoyage change de version (commande `publisher regenerate --policy …`).
- Écrit dans `kimoko_public` via une transaction (`pub.page`, `pub.block`, `pub.search_entry`) puis marque `publication_page` ; tout est idempotent (`upsert` par identifiant).

#### Pages futures (H-03)
`publication.on_page_archived(page)` : pour chaque publication active du document avec `include_future_pages=true`, crée une campagne de contrôles limitée à la page ; si tout `passed` → génère et publie la page + `PUBLICATION_PAGE_ADDED` ; sinon la page reste non publiée, la demande passe en `needs_correction` pour cette page (sans affecter les pages déjà publiées) et l'auteur est notifié.

#### Retrait, expiration, suspension
- `withdraw` / `expire` : `pub.publication.is_active=false`, suppression des lignes `pub.search_entry`, suppression des objets du bucket `public` (🟡 **H-23** : politique de conservation par défaut = suppression de la copie publique ; l'historique et l'empreinte restent dans `publication_history`), purge du cache, exposition OAI-PMH en `deleted`.
- `suspend` : `is_active=false` sans suppression des objets (reprise possible).
- Révocation d'un consentement → retrait automatique des pages concernées (outbox `ConsentRevoked`).

#### Portail public (Next.js)
Pages : accueil (recherche + organisations), résultats (filtres organisation, type, catégorie, période, domaine), organisation, publication (sommaire, vue ordonnée / chronologique), page (visionneuse + blocs + badges statut/origine/validation + « Non sourcé » + sources + bouton « Citer » + « Signaler »), mentions légales. Rendu serveur, cache HTTP court (`s-maxage=300`) avec clés de purge par publication. Accessibilité RGAA/WCAG 2.1 AA. Poids cible d'une page publique < 300 Ko hors image (connexion faible).

### 8.9 `provenance` — sources, statuts, validation, consentements

- **Badges** : chaque contenu expose `status`, `origin`, `validation_level` ; composant d'interface unique `<ContentBadges>` (couleur + icône + texte, jamais la couleur seule).
- **Changement de statut/validation** : `ProvenanceService.change(object, field, new_value, reason, actor)` vérifie `validation_transition_rule` (H-01), interdit toute action dont l'acteur est l'IA (`AI_CANNOT_VALIDATE`), écrit `status_change` + journal.
- **Validation graduée ✅** : l'auteur peut fixer `documented_fact` si au moins une source pointe vers une page archivée de la base (vérification automatique) ; « nouvelle connaissance » (phase 2–3) exige 1 à 2 validations de pairs indépendants (`knowledge_validation`, contrainte : validateur ≠ auteur) ; un comité/archiviste tranche les cas `contested`.
- **Contestation** : tout lecteur authentifié peut contester avec une source (`POST /api/v1/contestations`, phase 2) → `validated → contested`.
- **Type de source** : proposé par l'auteur, confirmé par l'archiviste ✅ ; indicateurs factuels (`author_identified`, `date_known`) saisis ; `corroboration_count` / `contradiction_count` calculés en phase 2 à partir des `passage_relation` validées.
- **Exports bibliographiques** : CSL-JSON → RIS / BibTeX (bibliothèque `citeproc-py` ou conversion maison simple).

### 8.10 `knowledge` — passages, entités, relations, fiches (phase 2)

Pipeline à l'archivage (une seule fois ✅) :
1. `knowledge.segment_page` : découpe `page_text` en passages (phrases groupées, ~80–200 mots, chevauchement nul, respect des limites de blocs), positions conservées.
2. `knowledge.embed_passages` : embeddings `bge-m3` (local) → `passage_embedding`.
3. `knowledge.extract_entities` : spaCy + GLiNER (types de `entity_kind`) → `entity_mention` (`origin='ai'`, `proposed`) ; rapprochement d'entités (*entity linking*) par nom normalisé + alias + contexte ; création d'entités candidates.
4. `knowledge.propose_relations` : candidats par similarité vectorielle + règles (même entité, même période) → classification de la relation par la couche IA avec **justification obligatoire** et passages cités → `passage_relation` `proposed`.
5. Validation humaine (archiviste / validateur) dans l'écran « File de validation ».

Garde-fous : jamais de relation sans au moins deux passages accessibles ; écarter l'évident (similarité > 0,95 ⇒ doublon probable, pas une « découverte ») et le trop lointain (seuil bas) ; fiches de personnes vivantes privées par défaut ✅ ; visibilité stricte des fiches (§6.9).

### 8.11 `ai` — couche IA unique et remplaçable (phase 2)

```python
class AiProvider(Protocol):
    async def complete(self, req: CompletionRequest) -> CompletionResult: ...
    async def embed(self, texts: list[str], model: str) -> list[list[float]]: ...

@dataclass(frozen=True)
class AuthorizedPassage:          # ne peut être construit que par knowledge.access.authorize_passages()
    passage_id: UUID
    text: str
    citation: str
    _token: object                # sentinelle privée, empêche la construction hors du module d'accès

class AiGateway:
    async def answer_with_sources(self, question: str, passages: list[AuthorizedPassage],
                                  settings: PluralitySettings, ctx: TenantContext) -> SourcedAnswer: ...
```

Règles imposées par la passerelle (pas par les appelants) :
- n'accepte que des `AuthorizedPassage` (INV-4) ; vérifie le quota de l'organisation ; vérifie `ai.allow_remote_provider` avant d'envoyer quoi que ce soit hors site ;
- prompts versionnés dans `ai/prompts/*.md` (gabarit + version) ; sortie **structurée** (JSON Schema) : chaque affirmation = `{text, status, citations: [passage_id…]}` ;
- post-traitement : toute affirmation sans citation valide (passage absent de la liste fournie) → `status` rétrogradé et marqué **« Non sourcé »** ; une référence inventée est supprimée et signalée ;
- toute sortie est `origin='ai'`, `validation_level='proposed'` ; jamais `documented_fact` ;
- trace complète dans `ai_trace` + journal `AI_CALL` (identifiants des passages, pas leur texte) ;
- les données clients ne sont jamais utilisées pour l'entraînement (fournisseurs distants configurés en conséquence ; option par défaut : modèles locaux).

### 8.12 Application web privée (PWA)

Écrans prioritaires (doc global §1.9) et routes :

| Écran | Route | Contenu |
|---|---|---|
| Mes documents | `/documents` | liste, état (badge), recherche, « Nouveau document », « Importer » |
| Atelier d'un document | `/documents/:id` | pages archivées (cadenas, numéro, date) puis brouillons (réordonnables), vue chronologique, publications, membres, bouton « Sceller » |
| Éditeur de page | `/documents/:id/pages/:pageId/edit` | blocs (texte TipTap, image, PDF, audio), par bloc : sources, sensibilité, statut ; métadonnées de page ; sauvegarde automatique (local + serveur) |
| Archiver la page | modal depuis l'éditeur | aperçu PDF/A, liste des contrôles, confirmation « Cette page deviendra définitive » |
| Import | `/imports/:id` | progression, revue page par page, accepter |
| Publication | `/documents/:id/publish` | choix du périmètre (document / pages / blocs), options, déclaration, résultats des contrôles |
| Recherche | `/search` | résultats avec extraits, ouverture sur la page au bon passage |
| Administration | `/admin/*` | membres, rôles, journal, intégrité, registre, signalements |

Hors connexion (P11) :
- Service worker (Workbox) : cache de l'application ; **Dexie** stocke les brouillons, les fichiers capturés (photos, audio via `MediaRecorder`) et une **file d'opérations** (`op_id` UUIDv7).
- Au retour du réseau : envoi des fichiers (multipart repris par part) puis `POST /sync/drafts` ; conflits affichés à l'utilisateur (la version serveur l'emporte par défaut, la version locale est conservée comme copie de brouillon).
- Indicateur permanent de l'état de synchronisation ; aucune action irréversible hors ligne.
- Photos en connexion faible, 🟡 **H-24** : l'original est toujours envoyé (valeur de conservation) ; une version réduite est envoyée d'abord pour l'aperçu si la connexion est faible, l'original suit.

### 8.13 `immersion` (phase 2)

- Création : sujet / question / hypothèse ; configuration (moteur de pluralité §4.4) ; corpus : `org` (membres) ou `public_only` (visiteurs, H-05).
- **Explorer** : `search.HybridBackend` sur les passages **autorisés** ; élargissement du champ selon `field_opening` (strict = mots-clés et voisins sémantiques proches ; élargi = entités liées ; interdisciplinaire = passages proches dans d'autres catégories ; libre = graphe à profondeur `depth`).
- **Rapprocher** : regroupement des passages par `passage_relation` validées puis proposées (étiquetées), affichage par famille (accord, désaccord, logique, cadre).
- **Confronter** : vue thèse/antithèse ; « l'autre aspect » = requête de passages ayant des relations `opposition`/`nuance`/`exception` avec les passages épinglés ; **jamais d'opposition fabriquée** : si aucun passage contraire n'existe, le système le dit (« Aucune source contraire trouvée dans le corpus accessible »).
- **Dialoguer** : `AiGateway` en flux SSE ; le système pose des questions des 7 catégories (gabarits) ; les réponses de l'utilisateur deviennent des `knowledge_contribution` `proposed`.
- **Produire** : livrables (dossier thématique, synthèse comparative, etc.) générés en document **brouillon** de la plateforme via « Enregistrer comme document » (H-13), chaque affirmation liée à son passage.
- Historique complet (`immersion_history`), pause/reprise.

### 8.14 `laboratory`, `transmission`, `watch`, `decision` (phases 3–4)

| Module | Phase | Points de conception |
|---|---|---|
| `laboratory` (laboratoire d'idées) | 3 (manuel possible dès 2) | Objet `research_idea` indépendant de la conversation ; cycle §4.6 (`stage`) + `lifecycle` (`on_hold`, `abandoned`, `refuted` conservés) ; privé par défaut ; mode confidentiel avant brevet (exclu de toute recherche autre que celle de son auteur, exclu de l'IA distante) ; votes = priorisation seulement ✅. |
| `transmission` (transmission) | 3 | Ressources pédagogiques = documents de la plateforme (archivables/publiables) ; générateur de questions/exercices via `AiGateway` à partir de passages **publiés ou autorisés à l'usage pédagogique** (`consent.scope='educational_use'`) ; chaque question renvoie à ses pages. |
| `watch` (veille) | 3 | Sujet surveillé = requête enregistrée + entités ; déclencheurs : événements `PageArchived` (organisation) et `PublicationPublished` (portail), connecteurs externes (H-04) ; alerte uniquement sur contenu visible par l'utilisateur, jamais sur un brouillon ; alerte « contradiction » = nouvelle `passage_relation` `opposition` touchant une connaissance suivie, avec les deux passages. |
| `decision` (moteur de décision) | 4 | Scénarios = livrables avec sources, hypothèses et trous documentaires obligatoires ; aucun scénario sans source affiché ; pas de recommandation par défaut. |
| `discovery` (découverte de l'inconnu) | 4 | Analyses du graphe : clusters très documentés mais peu reliés (faible densité inter-clusters), contradictions non résolues (relations `opposition` sans `explanation`), zones peu documentées ; sorties au statut `emerging_idea`, 3 à 5 pistes classées, notées par l'utilisateur (pertinente / banale / absurde) pour l'apprentissage du classement. |

---

## 9. Arborescence du dépôt

Monodépôt (`kimoko-platform/`) :

```
kimoko-platform/
├── CLAUDE.md                         # règles pour Claude Code (section 15)
├── README.md
├── Makefile                          # raccourcis : make dev, make test, make lint, make migrate...
├── .editorconfig  .gitignore  .pre-commit-config.yaml
├── .github/workflows/
│   ├── backend.yml                   # lint, mypy, tests, migrations up/down, import-linter
│   ├── frontend.yml                  # lint, typecheck, vitest, build
│   ├── e2e.yml                       # Playwright sur compose complet
│   └── security.yml                  # pip-audit, pnpm audit, trivy
├── contracts/
│   ├── openapi-private.json          # généré, versionné (snapshot)
│   └── openapi-public.json
├── docs/
│   ├── adr/                          # décisions d'architecture (0001-hypotheses-initiales.md, ...)
│   ├── dossier-technique.md          # ce document
│   ├── storage-format.md             # format de chiffrement et d'export
│   ├── runbooks/                     # restauration, rotation des clés, incident d'intégrité
│   └── glossary.md
├── backend/
│   ├── pyproject.toml                # uv ; ruff ; mypy ; pytest ; import-linter
│   ├── uv.lock
│   ├── alembic.ini
│   ├── Dockerfile                    # image api / worker / public-api
│   ├── Dockerfile.ingest             # image worker-ingest (tesseract, libreoffice, ffmpeg, ocrmypdf, verapdf, whisper)
│   ├── migrations/
│   │   ├── private/versions/         # base kimoko_private
│   │   └── public/versions/          # base kimoko_public
│   ├── src/kimoko/
│   │   ├── __init__.py
│   │   ├── cli.py                    # kimoko api | worker | public-api | bootstrap | publisher rebuild | audit verify
│   │   ├── main_api.py               # application FastAPI privée
│   │   ├── main_public_api.py        # application FastAPI publique (n'importe que public_api/*)
│   │   ├── worker.py                 # application Procrastinate
│   │   ├── core/
│   │   │   ├── config.py  db.py  tenancy.py  security.py  audit.py  events.py
│   │   │   ├── hashing.py  ids.py  errors.py  clock.py  i18n.py  pagination.py  idempotency.py
│   │   │   └── locale/fr/LC_MESSAGES/
│   │   ├── modules/
│   │   │   ├── identity/      {api.py, router.py, domain/, services/, repositories/, models.py, schemas.py, policies.py}
│   │   │   ├── storage/       {..., object_store.py, envelope.py, keys.py, fixity.py, tasks.py}
│   │   │   ├── provenance/    {..., transitions.py}
│   │   │   ├── documents/
│   │   │   ├── archiving/     {..., domain/prechecks.py, domain/manifest.py, services/archive.py,
│   │   │   │                   services/seal_document.py, services/import_.py, services/erratum.py,
│   │   │   │                   services/withdrawal.py, templates/page.html, tasks.py}
│   │   │   ├── ingestion/     {ocr/, transcription/, conversion/, derivatives.py, tasks.py}
│   │   │   ├── search/        {backends/postgres_fts.py, backends/base.py, ...}
│   │   │   ├── publication/   {checks/, generator/, publisher/, workflows/, tasks.py, ...}
│   │   │   ├── admin/         # journal, intégrité, registre, supervision
│   │   │   ├── knowledge/     # phase 2
│   │   │   ├── ai/            # phase 2 {gateway.py, providers/, prompts/}
│   │   │   ├── immersion/     # phase 2
│   │   │   ├── laboratory/    # phases 2-3
│   │   │   ├── transmission/  # phase 3
│   │   │   └── watch/         # phase 3
│   │   └── public_api/                # service public séparé
│   │       ├── models.py              # modèles du schéma pub
│   │       ├── routers/ {publications.py, search.py, cite.py, reports.py, oai_pmh.py}
│   │       └── schemas.py
│   └── tests/
│       ├── conftest.py               # testcontainers postgres + minio, fabriques, horloge figée
│       ├── factories/
│       ├── unit/<module>/
│       ├── integration/<module>/
│       ├── invariants/               # un test par INV-x (section 2)
│       ├── security/                 # canaris, isolation, RLS, fuites
│       ├── contract/                 # snapshot OpenAPI, schemathesis
│       └── fixtures/files/           # docx, xlsx, pptx, pdf, tiff, jpg, wav (petits, libres de droits)
├── frontend/
│   ├── package.json  pnpm-workspace.yaml  tsconfig.base.json
│   ├── apps/
│   │   ├── web/                      # PWA privée (Vite + React)
│   │   │   ├── src/{routes/, features/<domaine>/, offline/, api/ (client généré), i18n/, main.tsx}
│   │   │   └── tests/
│   │   └── portal/                   # Next.js (portail public)
│   │       ├── app/{(public)/, p/[org]/[slug]/[number]/, search/, o/[org]/}
│   │       └── tests/
│   ├── packages/
│   │   ├── ui/                       # composants partagés (shadcn/ui), <ContentBadges>, <Unsourced>, <Citation>
│   │   ├── api-private/              # types générés depuis contracts/openapi-private.json
│   │   ├── api-public/               # types générés depuis contracts/openapi-public.json
│   │   └── i18n/                     # catalogues fr, en
│   └── e2e/                          # Playwright
└── infra/
    ├── compose/
    │   ├── docker-compose.yml        # dev complet
    │   ├── docker-compose.prod.yml   # surcharge production
    │   └── .env.example
    ├── caddy/Caddyfile
    ├── keycloak/realm-kimoko.json  # realm d'import (clients web, portal, api)
    ├── minio/{policies/*.json, init.sh}   # buckets, Object Lock, politiques par service
    ├── postgres/init/{01-roles.sql, 02-databases.sql}
    ├── openbao/{config.hcl, init.sh}
    ├── backup/{pgbackrest.conf, restic.sh}
    └── observability/{prometheus.yml, grafana/, loki/}
```

---

## 10. Plan de phasage en epics et tâches

Chaque epic se termine par une **démonstration** et des **critères d'acceptation vérifiables** (tests automatisés quand c'est possible). L'ordre est à respecter : chaque epic dépend des précédents. Une tâche = une branche = une PR (taille cible < 600 lignes de diff hors fichiers générés).

### Phase 1 — Noyau (MVP pilote)

#### E0 — Fondations du dépôt et de l'infrastructure de développement
| Tâche | Contenu |
|---|---|
| E0.1 | Arborescence (section 9), `pyproject.toml` (uv, ruff, mypy strict, pytest, import-linter), `package.json` (pnpm workspaces), pre-commit, `Makefile` |
| E0.2 | `docker-compose.yml` dev : postgres (2 bases, rôles `app_owner`, `app_rw`, `publisher_writer`, `public_reader`), minio (4 buckets, Object Lock sur `archive`, clés par service), keycloak (realm importé), openbao (dev), clamav, caddy |
| E0.3 | `core` : config, db (UnitOfWork asynchrone + `SET LOCAL`), ids, clock, errors (`problem+json`), pagination, i18n |
| E0.4 | CI GitHub Actions : lint, types, tests avec Testcontainers, `alembic upgrade head` puis `downgrade base` |
| E0.5 | ADR 0001 (hypothèses H-01 à H-24), ADR 0002 (stack), ADR 0003 (séparation privée/publique) |

**Critères d'acceptation** : `make dev` démarre tous les services ; `make test` passe ; `GET /api/v1/health` et `GET /public/v1/health` répondent 200 ; la CI est verte ; `import-linter` est configuré avec les contrats de la section 11.3.

#### E1 — Identité, organisations, rôles, isolation
| Tâche | Contenu |
|---|---|
| E1.1 | Tables `organization`, `app_user`, `role`, `membership`, `membership_role`, `platform_role` + seed des rôles |
| E1.2 | Validation JWT Keycloak, provisionnement juste à temps, rattachement à l'organisation principale (`visitor`) |
| E1.3 | `TenantContext`, en-tête `X-Organization-Id`, `AccessPolicy` + matrice de permissions (5.2) |
| E1.4 | RLS sur toutes les tables avec `organization_id` (fonction de migration `enable_tenant_rls(table)`) |
| E1.5 | Endpoints `/me`, membres, invitations, rôles ; commande `kimoko bootstrap` |

**Critères** : un utilisateur de l'organisation A ne voit **aucune** ligne de l'organisation B même en requête SQL directe avec le rôle `app_rw` et `app.current_org_id` = A (test) ; une ressource de B demandée par A → 404 ; un nouveau compte libre est `visitor` de l'organisation principale ; `central_supervisor` ne lit aucune table de contenu.

#### E2 — Journal chaîné et outbox
| Tâche | Contenu |
|---|---|
| E2.1 | Table `audit_log`, trigger append-only, `AuditLog.append` (verrou consultatif, JCS, chaînage) |
| E2.2 | `audit.verify_chain` (tâche + commande + endpoint) |
| E2.3 | `outbox_event`, dispatcher Procrastinate, `LISTEN/NOTIFY` |
| E2.4 | `idempotency_key` + middleware |

**Critères** : 1 000 opérations concurrentes produisent une chaîne valide sans trou de `seq` ; toute modification manuelle d'une entrée (avec le rôle propriétaire, en contournant le trigger) est détectée par `verify_chain` ; un `UPDATE` ou `DELETE` avec `app_rw` échoue ; un événement outbox est traité exactement une fois du point de vue métier (idempotence) même si le worker redémarre.

#### E3 — Stockage, téléversement, antivirus, chiffrement
| Tâche | Contenu |
|---|---|
| E3.1 | `ObjectStore` S3, adressage par contenu, `file_object` |
| E3.2 | `KeyProvider` (Local + OpenBao), `Envelope` AES-GCM par segments, `docs/storage-format.md` |
| E3.3 | Téléversement multipart présigné (`/uploads`), vérification taille + SHA-256 + type réel |
| E3.4 | `ingestion.scan_upload` (ClamAV) |
| E3.5 | URL de téléchargement présignées courtes + journal `FILE_ACCESSED` |

**Critères** : un fichier de 500 Mo est envoyé en parts reprises après coupure simulée ; une empreinte annoncée fausse → `UPLOAD_HASH_MISMATCH` ; le fichier de test EICAR est refusé ; les objets privés sont illisibles sans DEK (lecture brute du bucket = octets chiffrés).

#### E4 — Documents, pages et blocs en construction (P1, P2)
| Tâche | Contenu |
|---|---|
| E4.1 | Tables `document`, `document_member`, `page`, `block`, `source_type`, `source`, `block_source`, `consent`, `status_change` |
| E4.2 | Services et endpoints documents (création, liste « Mes documents », mise à jour) |
| E4.3 | Pages brouillons : ajout à la fin, mise à jour (ETag/If-Match), suppression, réordonnancement (H-07) |
| E4.4 | Blocs : texte (ProseMirror → texte brut serveur), image, PDF, audio ; réordonnancement |
| E4.5 | Sources (création, liaison, type proposé), consentements (avec preuve), sensibilité par bloc |
| E4.6 | Contributeurs invités (H-08) |
| E4.7 | Front : écrans « Mes documents », « Atelier », « Éditeur de page » (sans archivage) |

**Critères** : P1 et P2 du doc global ; un brouillon n'est visible que par l'auteur et ses invités (R1) ; un invité ne peut ni archiver ni sceller ; deux modifications concurrentes → la seconde reçoit 412.

#### E5 — Archivage et scellement d'une page (P3) — **epic critique**
| Tâche | Contenu |
|---|---|
| E5.1 | Contrôles R5 (`prechecks.py`) |
| E5.2 | Rendu PDF/A (WeasyPrint, gabarit, polices libres embarquées) + validation veraPDF (image `worker-ingest`) |
| E5.3 | `archive:preview` + `archive_token` |
| E5.4 | `archive` transactionnel : DEK de page, copie vers `archive` + Object Lock, manifeste, numéro, `page_seal`, journal, outbox |
| E5.5 | Triggers d'immutabilité (`trg_page_immutable`, `trg_block_immutable`, `trg_block_source_immutable`, `trg_document_state`) |
| E5.6 | Archivage groupé (H-07) |
| E5.7 | `storage.orphan_sweep` |
| E5.8 | Front : modal « Archiver la page » (aperçu, contrôles, confirmation), cadenas, empreinte, citation |

**Critères** : P3 ; INV-1, INV-2, INV-6, INV-7 couverts par tests ; toute tentative de modification d'une page archivée (API **et** SQL direct) échoue ; deux archivages concurrents dans le même document obtiennent des numéros consécutifs distincts ; le manifeste re-haché = `sealed_hash` ; le PDF/A passe veraPDF ; un brouillon modifié après l'aperçu → `ARCHIVE_TOKEN_STALE`.

#### E6 — Texte reconnu et dérivés
| Tâche | Contenu |
|---|---|
| E6.1 | `recognize_page` : texte natif, Tesseract (hOCR → JSON positions), faster-whisper (mots horodatés) |
| E6.2 | `page_text` + configuration FTS `french_unaccent` |
| E6.3 | Dérivés (miniatures, versions légères, Opus) |
| E6.4 | `rerun_ocr` (nouveau moteur sans toucher au scellé) |

**Critères** : un scan de test en français est retrouvé par un mot qu'il contient ; les positions permettent de surligner le mot dans la visionneuse ; un audio de 2 min est transcrit avec horodatage par mot ; relancer l'OCR ne modifie ni `sealed_hash` ni les objets `archive`.

#### E7 — Import d'un fichier (P4)
| Tâche | Contenu |
|---|---|
| E7.1 | `imported_file`, `import_page_preview`, machine à états |
| E7.2 | Conversions (LibreOffice, OCRmyPDF, images, ZIP d'images), découpe par page, versions d'outils enregistrées |
| E7.3 | Revue page par page + acceptation → pages archivées dans l'ordre (R12) ; ajout à un document importé non scellé (R13) |
| E7.4 | Front : écran d'import |

**Critères** : P4 ; un `.docx` de 5 pages donne 5 pages archivées en PDF/A valides ; l'original et la représentation ont chacun leur empreinte ; `conversion_engine` est renseigné ; un fichier corrompu donne un état `failed` lisible.

#### E8 — Scellement du document, erratum, chronologie (P6, P7)
| Tâche | Contenu |
|---|---|
| E8.1 | `DocumentSealService` + trigger `trg_page_insert_sealed_doc` |
| E8.2 | Erratum (`corrects_page_id`, renvoi calculé) |
| E8.3 | Vue chronologique (`/timeline`) |
| E8.4 | Lien « suite » entre documents (H-10) |

**Critères** : P6, P7 ; INV-10 ; sceller avec un brouillon restant → `DRAFT_PAGES_REMAIN` ; après scellement le bouton « Ajouter une page » disparaît et l'API refuse.

#### E9 — Recherche privée (P10)
| Tâche | Contenu |
|---|---|
| E9.1 | `PostgresFtsBackend` avec filtre de droits **dans la requête** |
| E9.2 | Endpoint `/search`, extraits, positions, citation |
| E9.3 | Front : écran Recherche + ouverture au bon passage |

**Critères** : P10 ; jeu d'évaluation de 50 requêtes sur le corpus de test : la bonne page est dans les 5 premiers résultats pour ≥ 90 % ; aucun résultat d'une autre organisation ni du brouillon d'un autre auteur (tests canaris).

#### E10 — Module Publication : demandes, autorisation, contrôles (P5)
| Tâche | Contenu |
|---|---|
| E10.1 | Tables §6.4, machine à états, déclaration de responsabilité versionnée |
| E10.2 | Résolution du périmètre (document / pages / blocs, exclusions, pages futures) |
| E10.3 | Cadre des règles `PublicationCheck` + règles phase 1 (§8.8) |
| E10.4 | Override humain d'un `uncertain` (jamais d'un `failed` bloquant) |
| E10.5 | Front : écran Publication (périmètre, contrôles, corrections) |

**Critères** : P5 ; INV-3 (périmètre non archivé refusé), INV-11 (un `uncertain` ou `error` bloque) , INV-12 ; chaque résultat conserve règle, version, gravité, preuve.

#### E11 — Base publique, publisher, API publique, portail (P8, P9)
| Tâche | Contenu |
|---|---|
| E11.1 | Migrations `kimoko_public` (§6.5), rôles `publisher_writer` / `public_reader` |
| E11.2 | Générateur de copie publique (page entière réutilisée et nettoyée ; publication partielle rendue) + texte public filtré |
| E11.3 | Publisher : upsert idempotent dans `pub.*`, bucket `public`, `publisher rebuild` |
| E11.4 | Service `public-api` (endpoints §7.4) ; contrat d'import vérifié (n'importe rien de `modules/`) |
| E11.5 | OAI-PMH `oai_dc` |
| E11.6 | Portail Next.js : accueil, recherche multi-organisations + filtres, organisation, publication (ordre / chronologie), page, citer, signaler |
| E11.7 | Pages futures (H-03) |

**Critères** : P8, P9 ; un bloc exclu n'apparaît ni dans la page publique, ni dans le texte public, ni dans la recherche publique, ni dans les métadonnées du PDF public (test canari) ; une page publiée affiche la même citation stable que dans l'espace privé ; « Non sourcé » affiché pour un bloc sans source ; le validateur OAI-PMH (outil `oai-pmh-validator` ou équivalent) passe ; l'API publique démarre et fonctionne **sans** variable de connexion à la base privée.

#### E12 — Retrait, expiration, suspension, signalements, retrait de page (H-02)
| Tâche | Contenu |
|---|---|
| E12.1 | Retrait / expiration (tâche quotidienne) / suspension / reprise ; purge index, objets, cache ; OAI `deleted` |
| E12.2 | Signalements publics (H-12) |
| E12.3 | Révocation de consentement → retrait automatique |
| E12.4 | Retrait exceptionnel de page (double validation, quarantaine, effacement cryptographique, mention publique) |

**Critères** : après retrait, la page n'est plus accessible (404 sur l'API publique, absente de la recherche, objet absent du bucket public) et la page archivée est intacte (`sealed_hash` inchangé) ; après effacement cryptographique, l'objet `archive` existe mais n'est plus déchiffrable et la mention de retrait est visible au numéro de la page.

#### E13 — Administration, intégrité, sauvegardes (P12)
| Tâche | Contenu |
|---|---|
| E13.1 | Écrans admin : membres, rôles, journal (filtres), vérification de chaîne |
| E13.2 | `fixity_sweep` sur toutes les copies + rapports + alertes |
| E13.3 | Réplication MinIO, pgBackRest, restic ; runbook de restauration **testé** |
| E13.4 | Export autonome d'un document (BagIt + Dublin Core + PREMIS + manifestes) |
| E13.5 | Registre des traitements ; supervision centrale (anomalies sans contenu) |

**Critères** : P12 ; une altération volontaire d'un objet de la réplique est détectée en moins de 30 jours (test accéléré : immédiatement par vérification ciblée) ; une restauration complète depuis sauvegarde sur une machine vierge est réalisée et documentée ; l'export d'un document scellé se vérifie hors plateforme avec un script fourni (`verify_export.py` sans dépendance au code de la plateforme).

#### E14 — PWA hors connexion (P11)
| Tâche | Contenu |
|---|---|
| E14.1 | Service worker, cache de l'application, installation |
| E14.2 | Dexie : brouillons, fichiers capturés (photo, audio), file d'opérations |
| E14.3 | `/sync/drafts`, gestion des conflits, reprise des téléversements |
| E14.4 | Mode « connexion faible » (aperçus réduits d'abord, H-24) |

**Critères** : P11 ; scénario Playwright : passer hors ligne, créer un document, 3 pages avec photo, texte et audio, revenir en ligne → tout est synchronisé sans doublon (idempotence), y compris après une coupure au milieu de la synchronisation.

#### E15 — Durcissement et recette pilote
| Tâche | Contenu |
|---|---|
| E15.1 | Tests de charge (Locust/k6) au dimensionnement pilote ×3 (30 000 pages, 150 utilisateurs) |
| E15.2 | Revue de sécurité (OWASP ASVS niveau 2), tests d'intrusion basiques, en-têtes |
| E15.3 | Accessibilité (axe-core en CI, revue manuelle) ; poids des pages portail |
| E15.4 | Tableaux de bord Grafana : pages archivées, utilisateurs actifs (critère de passage), erreurs, files de tâches |
| E15.5 | Documentation utilisateur (FR) des 7 écrans prioritaires |

**Critères de sortie de phase 1** : tous les parcours P1–P12 passent en e2e ; tous les tests d'invariants et canaris passent ; critères de réussite du pilote mesurables dans Grafana (§2.10 du doc global).

### Phase 2 — Recherche relationnelle, patrimoine de connaissances, immersion individuelle

| Epic | Contenu | Critères d'acceptation principaux |
|---|---|---|
| E20 — Passages et recherche par le sens | `passage`, `passage_embedding` (pgvector), `HybridBackend` (RRF), reprise du corpus existant | La recherche hybride améliore le score du jeu d'évaluation ; les passages ne viennent que de pages archivées |
| E21 — Couche IA | `AiGateway`, fournisseurs (Ollama/vLLM, distant optionnel), prompts versionnés, sortie structurée, « Non sourcé » automatique, `ai_trace`, quotas | Une référence inventée par le modèle (test avec faux fournisseur) est supprimée et signalée ; aucun passage non autorisé n'est jamais envoyé (test canari sur la charge utile) |
| E22 — Patrimoine de connaissances | Extraction d'entités, fiches, relations entre entités, file de validation, fiches de personnes vivantes privées, visibilité stricte, fiches publiques via publisher | Une fiche ne révèle ni compteur global ni lien fondé sur un document privé (test) |
| E23 — Relations entre passages | 12 types de relations, justification obligatoire, validation humaine, graphe (`/graph`) | Une relation IA reste `proposed` tant qu'une personne ne l'a pas validée |
| E24 — Validation graduée et contestation | Pairs indépendants, comité, contestation sourcée, annotation de source (H-22), RFC 3161 (H-17) | Un validateur ne peut pas valider sa propre contribution |
| E25 — Immersion individuelle | Explorer, rapprocher, confronter, dialoguer (SSE), livrables → documents (H-13), pause/reprise ; mode visiteur sur le public (H-05) | Une immersion d'un visiteur n'accède qu'à l'index public ; « l'autre aspect » ne fabrique pas d'opposition |
| E26 — Laboratoire d'idées manuel | `research_idea` et cycle, privé par défaut | États `on_hold` / `abandoned` / `refuted` conservés |

**Critère d'entrée** (doc global) : 500 pages archivées et 30 utilisateurs actifs.

### Phase 3 — Transmission, veille, immersion collaborative, laboratoire d'idées

E30 Transmission (parcours, questions, exercices sourcés) · E31 Immersion collaborative (rôles, votes de priorisation, synthèse des convergences/divergences) · E32 Laboratoire d'idées assisté par IA · E33 Veille (requêtes surveillées, alertes internes, portail) · E34 Connecteurs externes (H-04) · E35 Identifiants pérennes ARK/DOI, ORCID, exports RIS/BibTeX enrichis · E36 OpenSearch si les volumes l'exigent.

### Phase 4 — Découverte de l'inconnu et décision

E40 Découverte de l'inconnu (analyses du graphe, 3–5 pistes classées et notées) · E41 Moteur de décision (scénarios sourcés, trous documentaires) · E42 Passage à l'échelle (partitionnement, instances séparées, éventuellement Kafka/Kubernetes).

---

## 11. Conventions de code

### 11.1 Généralités
- **Langue** : identifiants, noms de tables, commits en **anglais** ; messages d'interface, messages d'erreur utilisateur, documentation, ADR en **français**. Aucun texte d'interface en dur : clés i18n.
- **Commits** : Conventional Commits (`feat(archiving): seal page transactionally`), une PR par tâche, référence de l'epic (`E5.4`) dans le titre de la PR.
- **Branches** : `epic/E5-archiving`, `task/E5.4-archive-transaction`.
- Toute hypothèse nouvelle ou tout écart avec ce dossier → **ADR** dans `docs/adr/NNNN-titre.md` (contexte, décision, conséquences).

### 11.2 Python
- Python 3.12, `ruff` (lint + format, ligne 100), `mypy --strict` sans `Any` implicite ; `from __future__ import annotations`.
- Asynchrone partout côté API (`asyncpg`, `aioboto3`) ; les traitements lourds (OCR, conversion, rendu PDF) **uniquement dans les workers**, jamais dans une requête HTTP — sauf le rendu d'aperçu d'une page saisie (WeasyPrint, < 2 s), exécuté dans un pool de processus.
- Les modèles ORM ne sortent jamais d'un module : les services renvoient des **DTO Pydantic** ou des **dataclasses de domaine**.
- Le domaine (`domain/`) est pur : pas d'E/S, pas de SQLAlchemy, testable unitairement.
- Une transaction = un `UnitOfWork` ; journal (`AuditLog.append`) et outbox **dans la même transaction** que la modification métier.
- Les tâches Procrastinate sont idempotentes, portent `organization_id`, et sont rejouables ; aucune tâche ne suppose un ordre d'exécution sans le vérifier.
- Pas de SQL brut hors `repositories/` et `migrations/` ; SQL brut autorisé pour FTS et requêtes complexes, toujours paramétré.
- Les heures viennent de `core.clock` (jamais `datetime.now()` directement).
- Journalisation technique structurée (JSON, `structlog`) sans contenu documentaire ni donnée personnelle.

### 11.3 Contrats de dépendances (`import-linter`)

```ini
[importlinter]
root_packages = kimoko

[importlinter:contract:public-api-isolation]
name = Le service public n'importe jamais les modules privés
type = forbidden
source_modules = kimoko.public_api, kimoko.main_public_api
forbidden_modules = kimoko.modules

[importlinter:contract:layers]
name = Couches
type = layers
layers =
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

La règle « un module n'importe un autre module que par sa façade `api.py` » n'est pas exprimable simplement dans `import-linter` : elle est vérifiée par le script `backend/scripts/check_module_boundaries.py` (analyse AST : tout import `kimoko.modules.<x>.<y>` depuis un module différent de `<x>` doit avoir `<y> == "api"`), exécuté en CI et en pre-commit.

### 11.4 TypeScript / React
- `strict: true`, pas de `any` ; ESLint (`@typescript-eslint`, `react-hooks`, `jsx-a11y`) ; Prettier.
- Client API **généré** depuis `contracts/*.json` (`openapi-typescript` + `openapi-fetch`) ; jamais de type d'API écrit à la main.
- Organisation par fonctionnalité (`features/documents`, `features/archiving`, …) ; TanStack Query pour l'état serveur ; pas de store global hors état hors ligne (Dexie).
- Composants d'affichage de confiance **obligatoires** et uniques : `<ContentBadges status origin validation>`, `<Unsourced>`, `<Citation>`, `<SealBadge>` (cadenas + empreinte courte + date).
- Le portail (`apps/portal`) n'importe jamais `packages/api-private` (règle ESLint `no-restricted-imports`).

### 11.5 Base de données et migrations
- Une migration Alembic par tâche qui change le schéma ; migrations **réversibles** (testées en CI up/down) sauf mention ADR.
- Triggers, politiques RLS et droits (`GRANT`/`REVOKE`) font partie des migrations.
- Noms : `ix_<table>_<cols>`, `uq_…`, `fk_…`, `ck_…`, `trg_…`.
- Jamais de `DROP` d'une colonne d'une table scellée (`page`, `block`, `page_seal`, `audit_log`) : ces tables sont en ajout de colonnes uniquement.

### 11.6 Définition de « terminé » d'une tâche
1. Code + tests (unitaires, intégration, et invariant/canari si la tâche touche une règle de la section 2).
2. `make lint test` vert ; contrat OpenAPI mis à jour si l'API change.
3. Migration up/down testée.
4. Journalisation (`audit_log`) des opérations métier ajoutées.
5. Textes d'interface en français via i18n.
6. Documentation (ADR si décision, mise à jour de ce dossier si le contrat change).

---

## 12. Stratégie de tests

### 12.1 Pyramide

| Niveau | Outil | Portée | Cible |
|---|---|---|---|
| Unitaires | pytest, Vitest | domaine pur (machines à états, prechecks, manifeste, chaînage, résolution de périmètre, règles de contrôle) | rapides (< 30 s au total), couverture du domaine ≥ 90 % |
| Propriétés | **Hypothesis** | machines à états page/document/publication (séquences aléatoires d'actions : aucun chemin ne modifie une page archivée, ne réutilise un numéro, ne publie un brouillon) ; JSON canonique | inclus dans la CI |
| Intégration | pytest + **Testcontainers** (PostgreSQL 16 + pgvector, MinIO, ClamAV optionnel) | services + base réelle + triggers + RLS + stockage | chaque service |
| Contrat | snapshot OpenAPI + **Schemathesis** (fuzzing des endpoints à partir du contrat) | API privée et publique | chaque PR qui touche l'API |
| Bout en bout | **Playwright** sur compose complet | parcours P1–P12 | nightly + avant fusion des epics |
| Charge | k6 ou Locust | recherche, archivage concurrent, portail | E15 |
| Sécurité | tests canaris, ZAP baseline, pip-audit, trivy | fuites, isolation | chaque PR (canaris), hebdo (ZAP) |
| Accessibilité | axe-core (Playwright) | écrans prioritaires, portail | chaque PR front |

### 12.2 Tests d'invariants (dossier `tests/invariants/`)

Un fichier par invariant de la section 2, nommé `test_inv_01_archived_page_immutable.py`, etc. Chaque test vérifie **les deux niveaux** : via l'API (refus métier) et via SQL direct avec le rôle `app_rw` (refus de la base). Exemple INV-1 :

```python
async def test_archived_page_cannot_be_updated_via_sql(db_as_app_rw, archived_page):
    with pytest.raises(DBAPIError, match="page_sealed"):
        await db_as_app_rw.execute(
            text("UPDATE app.page SET title = 'x' WHERE id = :id"), {"id": archived_page.id})

async def test_archived_page_cannot_be_updated_via_api(client_author, archived_page):
    r = await client_author.patch(f"/api/v1/pages/{archived_page.id}", json={"title": "x"},
                                  headers={"If-Match": archived_page.etag})
    assert r.status_code == 409 and r.json()["code"] == "PAGE_SEALED"
```

### 12.3 Corpus de test

`tests/fixtures/files/` : petits fichiers libres de droits (docx, xlsx, pptx, odt, PDF texte, PDF scanné, TIFF, JPEG, ZIP d'images, WAV de 30 s en français, fichier EICAR, PDF avec JavaScript, image avec EXIF GPS, docx avec commentaires). Un **jeu d'évaluation de recherche** (`tests/fixtures/search_eval/` : 50 requêtes → page attendue, score en top 5, `make eval-search`, ADR 0056) mesure la pertinence (critère du pilote « la recherche retrouve la bonne page »).

### 12.4 Tests « canaris » anti-fuite (INV-4, INV-9)

Principe : insérer dans un document **privé** (ou un bloc exclu, ou une autre organisation) une chaîne unique aléatoire (`CANARY-7f3a…`) puis vérifier qu'elle **n'apparaît nulle part** où elle ne doit pas :
- réponses de l'API publique (toutes routes, y compris recherche, citations, OAI-PMH) ;
- base `kimoko_public` (recherche textuelle sur toutes les colonnes) et objets du bucket `public` (contenu et métadonnées des PDF) ;
- résultats de recherche privée d'un utilisateur d'une autre organisation ou d'un autre auteur (brouillons) ;
- compteurs (`total_estimate`) : la présence du canari ne doit pas changer les compteurs vus par un tiers ;
- (phase 2) charges utiles envoyées au fournisseur IA (faux fournisseur qui enregistre les requêtes), fiches, alertes de veille, suggestions.

### 12.5 Tests de restauration et d'intégrité
- Test automatisé mensuel en staging : restauration PostgreSQL + MinIO sur environnement vierge, puis `audit verify` et vérification d'intégrité complète.
- Test de l'export autonome : `verify_export.py` (script sans dépendance à la plateforme) valide empreintes et manifestes d'un export.

### 12.6 Données de test et déterminisme
- Fabriques (`factory_boy` ou fabriques maison asynchrones) par entité ; horloge figée (`core.clock`) ; UUIDv7 déterministes en test ; aucune dépendance réseau externe en CI (modèles Whisper/Tesseract « tiny » embarqués dans l'image de test ou marqués `@pytest.mark.slow`).

---

## 13. Exploitation, déploiement et observabilité

| Sujet | Disposition |
|---|---|
| Déploiement pilote | Docker Compose (`docker-compose.prod.yml`) sur un serveur chez un hébergeur du pays ; images versionnées (`kimoko-backend:1.0.0`), migrations exécutées par un conteneur `migrate` avant le démarrage de l'API |
| Configuration | Variables d'environnement documentées dans `.env.example` ; secrets en fichiers montés ; une configuration par organisation en base (`settings`) |
| Sauvegardes | PostgreSQL : pgBackRest (complète hebdomadaire, différentielle quotidienne, WAL continu, rétention 35 jours) ; MinIO : réplication de site temps réel + restic hebdomadaire hors site chiffré ✅ trois copies |
| Clés | Sauvegarde chiffrée de la configuration OpenBao (unseal keys partagées entre 3 personnes, schéma de Shamir 2/3) ; rotation annuelle des KEK (les DEK restent valides via `kek_ref` versionné) |
| Supervision | Métriques : files Procrastinate (longueur, âge), erreurs par endpoint, latence p95, taux de contrôles `failed/uncertain`, échecs d'intégrité, retard de réplication, âge de la dernière sauvegarde réussie, chaîne d'audit vérifiée ; alertes Grafana (e-mail) |
| Journaux techniques | Loki, 30 jours, sans contenu documentaire |
| Mises à jour | Fenêtre de maintenance ; `staging` d'abord ; retour arrière d'image possible (migrations réversibles) |
| Montée en charge (après pilote) | Instances PostgreSQL séparées privée/publique, réplicas en lecture, partitionnement par organisation, MinIO distribué (erasure coding), workers OCR sur GPU, OpenSearch, CDN pour le portail |
| Conformité | Registre des traitements, journal des accès aux originaux, politique de conservation documentée, référentiels OAIS/PREMIS dans l'export, préparation CoreTrustSeal à terme |

---

## 14. Glossaire métier → technique

| Terme métier (FR) | Identifiant technique |
|---|---|
| Organisation / organisation principale | `organization` / `organization.is_main` |
| Document | `document` |
| En construction / Archivé (archive vivante) / Scellé | `in_construction` / `archived` / `sealed` |
| Page en construction / archivée / retirée | `page.state = draft / archived / withdrawn` |
| Bloc (texte, image, PDF, audio) | `block.type = text / image / pdf / audio` |
| Passage | `passage` |
| Archiver (sceller) une page | `POST /pages/{id}/archive` |
| Sceller un document | `POST /documents/{id}/seal` |
| Empreinte | `sha256`, `sealed_hash` |
| Représentation archivable | `file_role = archival_rendition` |
| Page d'erratum | `page.corrects_page_id` |
| Source / type de source | `source` / `source_type` |
| « Non sourcé » | `is_unsourced` / `unsourced_accepted` |
| Fait documenté, interprétation, hypothèse, idée émergente, résultat expérimental | `documented_fact`, `interpretation`, `hypothesis`, `emerging_idea`, `experimental_result` |
| Origine : personne, IA, les deux | `human`, `ai`, `human_ai` |
| Proposition, à examiner, validée, contestée, rejetée | `proposed`, `under_review`, `validated`, `contested`, `rejected` |
| Consentement préalable, libre et éclairé | `consent_type = community_fpic` |
| Savoir sacré | `sensitivity = sacred` |
| Demande / autorisation / contrôle / publication | `publication_request` / `publication_authorization` / `publication_check_run`, `publication_check_result` / `publication` |
| Copie publique | `public_representation`, bucket `public` |
| Portail public partagé | service `portal` + `public-api` + base `kimoko_public` |
| Retrait / expiration / suspension | `withdrawn` / `expired` / `suspended` |
| Journal | `audit_log` |
| Fiche | `entity` + vue `entity_sheet` |
| Patrimoine de connaissances | module `knowledge` |
| Immersion | module `immersion` |
| Laboratoire d'idées | module `laboratory` |
| Transmission | module `transmission` |
| Veille | module `watch` |
| Découverte de l'inconnu | module `discovery` |

---

## 15. Annexe : CLAUDE.md

Le fichier `CLAUDE.md` à poser à la racine du dépôt est livré séparément (fichier `CLAUDE.md` joint). Il reprend, sous une forme courte et directive, les invariants (section 2), les commandes, les conventions (section 11) et la manière de travailler epic par epic (section 10). En cas de divergence, **ce dossier fait foi**, et la divergence doit être corrigée par une PR qui met à jour les deux fichiers.
