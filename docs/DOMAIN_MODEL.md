# DOMAIN_MODEL.md — Modèle du domaine de Kimoko

> **Pack Claude Code**, fichier 3/8 · **Version** 1.0 — 30/11/2026 · **Emplacement** : `docs/DOMAIN_MODEL.md`
> **Dérivé de** : document global (vision métier, règles R1–R21, parcours P1–P12, décisions ✅) et `docs/dossier-technique.md` (§1, §2, §6, §8, §14).
> **Lire avant de** : écrire du code dans `domain/` ou `services/`, ajouter une règle métier, un état, une transition, un événement, une opération journalisée ou un code d'erreur.

Ce document est **la référence des règles métier**. Il dit *ce qui est vrai dans le domaine* et *ce qui est permis*, indépendamment de la technique. Les tables et contraintes SQL sont dans `DATABASE_DESIGN.md`, les endpoints dans `API_SPECIFICATION.md`, la matrice complète des droits dans `SECURITY_MODEL.md`, le découpage en modules et les flux techniques dans `ARCHITECTURE.md`.

**Marqueurs** : ✅ décision de Gael · 🟡 H-xx hypothèse du dossier technique · 🔷 DOM-xx précision apportée par ce document là où ni le document global ni le dossier technique ne tranchaient (à reporter dans un ADR, comme les H-xx) · `police code` : identifiant technique à reprendre tel quel.

---

## Sommaire

1. [Le domaine en une page](#1-le-domaine-en-une-page)
2. [Langage commun (glossaire)](#2-langage-commun-glossaire)
3. [Contextes métier](#3-contextes-métier)
4. [Règles fondatrices R1–R21](#4-règles-fondatrices-r1r21)
5. [Entités et agrégats de la phase 1](#5-entités-et-agrégats-de-la-phase-1)
6. [Machines à états](#6-machines-à-états)
7. [Le triplet de confiance : statut, origine, validation](#7-le-triplet-de-confiance--statut-origine-validation)
8. [Sources, « Non sourcé » et consentements](#8-sources--non-sourcé--et-consentements)
9. [Cas d'usage : préconditions, effets, erreurs](#9-cas-dusage--préconditions-effets-erreurs)
10. [Règles de visibilité](#10-règles-de-visibilité)
11. [Événements de domaine](#11-événements-de-domaine)
12. [Opérations journalisées](#12-opérations-journalisées)
13. [Codes d'erreur métier](#13-codes-derreur-métier)
14. [Paramètres d'organisation (politiques métier)](#14-paramètres-dorganisation-politiques-métier)
15. [Domaine des phases 2 à 4 (réservé)](#15-domaine-des-phases-2-à-4-réservé)
16. [Précisions DOM-xx et questions encore ouvertes](#16-précisions-dom-xx-et-questions-encore-ouvertes)

---

## 1. Le domaine en une page

**Ce que fait la plateforme.** Elle permet à des organisations (laboratoires, communautés, institutions, auteurs indépendants rattachés à l'organisation principale) de constituer un **patrimoine documentaire page par page**, de le **sceller** pour qu'il fasse foi, d'en **publier** ce qu'elles décident sur un portail public partagé, puis (phases 2+) d'en **extraire et relier les connaissances**, de s'y **immerger** et d'en faire **émerger des idées**.

**Trois idées structurent tout le domaine.**

1. **Une page archivée ne change plus jamais** ✅. Archiver une page la scelle : contenu figé, empreinte, horodatage, identité de la personne qui archive. Modifier voudrait dire remplacer ; on corrige donc par une page d'erratum ajoutée à la fin. C'est ce qui rend inutile toute gestion de versions : une citation désigne une page archivée précise, pour toujours.
2. **Archivé ne veut pas dire public** ✅. Rien n'est public par défaut. L'auteur autorise, dans le cadre de son organisation, la publication d'un document, de pages ou de blocs archivés ; la plateforme contrôle automatiquement, génère une **copie publique séparée** et la diffuse. Retirer une publication ne touche pas la page archivée.
3. **Tout contenu dit d'où il vient et ce qu'il vaut** ✅. Chaque bloc porte un **statut** (fait documenté, interprétation, hypothèse…), une **origine** (personne, IA, les deux) et un **niveau de validation** ; ses sources sont typées ; sans source, il affiche « Non sourcé ». **L'IA propose, ne valide jamais.**

**Les trois espaces** ✅ :

| Espace | Contenu | Qui y accède |
|---|---|---|
| Espace documentaire privé (par organisation) | Originaux, documents, pages, blocs, texte reconnu privé, métadonnées, habilitations, consentements | Membres de l'organisation selon leurs droits |
| Espace central des publications | Demandes, autorisations, résultats de contrôle, copies publiques, index public, historique | Service central de publication |
| Portail public partagé | Uniquement les copies publiques et leurs métadonnées publiques | Tout le monde |

**Le pilote.** Un fonds communautaire de type Mouyondzi, porté par un laboratoire universitaire ✅ ; environ 10 000 pages et 50 utilisateurs ; contenus texte, image, PDF et audio court (pas de vidéo au départ ✅).

---

## 2. Langage commun (glossaire)

Ces termes ont **un seul sens** dans tout le projet (code, interface, documentation). L'identifiant technique est imposé ; ne pas inventer de synonyme.

Le **glossaire officiel de Kimoko** est celui du document global (§8) ; cette section en donne la correspondance technique. Les termes français sont ceux de l'interface ; les identifiants anglais sont ceux du code, de l'API et de la base.

### 2.1 Noyau documentaire

| Terme (FR, interface) | Identifiant | Définition |
|---|---|---|
| Organisation | `organization` | Entité propriétaire de fonds et de membres. Tout auteur appartient à une organisation ✅. |
| Organisation principale | `organization.is_main` | L'organisation qui exploite la plateforme ; reçoit les comptes créés librement (visiteurs, auteurs indépendants) ✅. Unique. |
| Membre, adhésion | `membership` | Lien entre un utilisateur et une organisation, porteur de rôles. |
| Document | `document` | Ensemble ordonné de pages, créé directement ou par import d'un fichier ✅. |
| Fonds institutionnel | `document.is_institutional` | Document dont l'organisation est responsable : archivistes et administrateurs peuvent y archiver, sceller, autoriser. |
| Document en construction | `document.state = in_construction` | Aucune page archivée. |
| Archive vivante | `document.state = archived` | Au moins une page archivée ; des pages peuvent encore être ajoutées à la fin. |
| Document scellé | `document.state = sealed` | Définitivement clos : plus aucune page ne peut être ajoutée. |
| Suite d'un document | `document.continues_document_id` | Lien vers le document dont celui-ci est la suite (tome 2) (H-10). |
| Page en construction | `page.state = draft` | Page modifiable, visible de son auteur et de ses contributeurs invités seulement (R1). |
| Page archivée | `page.state = archived` | Page scellée, immuable, numérotée pour toujours. |
| Page retirée | `page.state = withdrawn` | Page archivée retirée pour motif exceptionnel (H-02) ; son numéro reste réservé et une mention reste visible. |
| Numéro de page | `page.number` | Numéro définitif attribué à l'archivage ; jamais réutilisé ni modifié (R6). |
| Position de brouillon | `page.draft_position` | Ordre des pages en construction, modifiable (H-07). |
| Intitulé de section | `page.section_label` | Regroupement visuel libre (pas de chapitres en phase 1, H-07). |
| Bloc | `block` | Unité de contenu d'une page : `text`, `image`, `pdf`, `audio`. Porte sources, statut, origine, validation, sensibilité. |
| Archiver (sceller) une page | action `archive` | Rendre une page définitive (R2). |
| Sceller un document | action `seal` | Clore définitivement un document (R9). |
| Page d'erratum | `page.corrects_page_id` | Page ajoutée en fin de document pour corriger une page archivée (R3, H-06). |
| Renvoi d'erratum | calculé | Mention affichée sur la page corrigée (« Un erratum existe : voir page 57 »), calculée à la lecture. |
| Empreinte | `sha256`, `sealed_hash` | SHA-256 d'un contenu en clair ; `sealed_hash` = empreinte du manifeste de la page. |
| Manifeste | fichier `manifest` | Description canonique de la page scellée : métadonnées, empreintes de chaque fichier et de chaque bloc texte, consentements. C'est lui que l'on scelle (H-20). |
| Sceau | `page_seal` | Enregistrement du scellement : manifeste, empreinte, date, auteur de l'archivage. |
| Original | `file_role = import_original` | Fichier importé tel quel. Fait foi. |
| Représentation archivable | `file_role = archival_rendition` | Forme pérenne de la page (PDF/A-3b ou image d'origine). Fait foi. |
| Dérivé | `derivatives` | Texte reconnu, positions, miniatures, versions légères : recalculables, ne font pas foi (§2.7 du document global). |
| Texte reconnu | `page_text` | OCR, transcription ou texte natif, avec position de chaque mot ; dérivé versionné par moteur. |
| Import | `imported_file` | Fichier déposé pour créer un document, converti puis revu page par page (R10–R12). |
| Retrait exceptionnel | `page_withdrawal` | Procédure de retrait d'une page archivée (H-02). |
| Effacement cryptographique | `page_key` détruite | Rendre illisible le contenu d'une page sans supprimer d'objet, en détruisant sa clé. |
| Journal | `audit_log` | Registre en ajout seul, chaîné, de toutes les opérations (R20). |

### 2.2 Confiance et traçabilité

| Terme | Identifiant | Définition |
|---|---|---|
| Statut | `content_status` | Nature épistémique d'un contenu : `documented_fact` (fait documenté), `interpretation`, `hypothesis`, `emerging_idea` (idée émergente), `experimental_result` (résultat expérimental). |
| Origine | `content_origin` | Qui a produit le contenu : `human`, `ai`, `human_ai`. |
| Niveau de validation | `validation_level` | Degré d'examen : `proposed` (proposition), `under_review` (à examiner), `validated` (validée), `contested` (contestée), `rejected` (rejetée) (H-01). |
| Source | `source` | Référence qui fonde un contenu ; peut pointer vers une page archivée de la plateforme. |
| Type de source | `source_type` | Typologie ✅ : `peer_reviewed`, `institutional`, `book`, `technical_report`, `testimony`, `oral_source`, `personal_document`. Proposé par l'auteur, confirmé par un archiviste. |
| Indicateurs factuels | `author_identified`, `date_known`, `corroboration_count`, `contradiction_count` | Remplacent toute note de fiabilité ✅ (une note pénaliserait les savoirs oraux et communautaires). |
| « Non sourcé » | `is_unsourced`, `unsourced_accepted` | Mention obligatoire de tout contenu sans source (R18). |
| Sensibilité | `sensitivity_level` | `none`, `personal_data`, `identifiable_person`, `community_knowledge`, `restricted`, `sacred`. |
| Consentement | `consent` | Accord enregistré pour une personne ou une communauté, avec type, portée et preuve éventuelle. |
| Consentement communautaire préalable, libre et éclairé | `consent_type = community_fpic` | Consentement d'une communauté, preuve obligatoire (principes CARE, H-11). |
| Portée d'un consentement | `consent.scope` | `archive_only`, `archive_and_publish`, `educational_use`. |
| Savoir sacré | `sensitivity = sacred` | Jamais publiable (INV-12). Archivable seulement à la demande de la communauté. |

### 2.3 Publication

| Terme | Identifiant | Définition |
|---|---|---|
| Demande de publication | `publication_request` | Projet de publication d'un document : périmètre, options, cycle d'autorisation et de contrôle. |
| Périmètre | `publication_scope_item` | Éléments demandés : document entier, pages ou blocs archivés ; exclusions explicites. |
| Pages futures | `include_future_pages` | Option d'une autorisation « document entier » : inclut les pages archivées plus tard (R15 ✅). |
| Autorisation | `publication_authorization` | Acte d'un utilisateur habilité, avec acceptation d'une déclaration de responsabilité versionnée. |
| Règle de contrôle | `publication_policy` | Contrôle automatique versionné (famille, gravité, paramètres), global ou propre à une organisation. |
| Campagne de contrôles | `publication_check_run` | Exécution de toutes les règles actives sur une demande (ou une page future). |
| Résultat de contrôle | `publication_check_result` | `passed`, `failed`, `uncertain`, `error`, `skipped` ; **seul `passed` est un succès** (INV-11). |
| Publication | `publication` | Publication effective, visible sur le portail : `published`, `suspended`, `withdrawn`, `expired`. |
| Page publiée | `publication_page` | Lien entre une page archivée source et sa page publique (même numéro, blocs inclus). |
| Copie publique | `public_representation` | Fichiers publics générés une fois par page, séparés de l'archive (R16 ✅). |
| Historique de publication | `publication_history` | Trace de chaque autorisation, contrôle, mise en ligne, suspension, retrait, expiration, signalement (R17). |
| Signalement | `publication_report` | Alerte déposée depuis le portail (H-12). |
| Citation stable | identifiant public | « Mouyondzi, page 12, archivée le 23/11/2026 » ; forme technique `{org_slug}/{doc_slug}/p/{numéro}` (H-18). |

### 2.4 Acteurs

| Rôle | Identifiant | Portée | Phase |
|---|---|---|---|
| Visiteur | `visitor` | Organisation principale | 1 |
| Auteur | `author` | Organisation | 1 |
| Contributeur invité | `guest_contributor` | Document (via `document_member`) | 1 (H-08) |
| Archiviste référent | `archivist` | Organisation | 1 |
| Validateur (pairs) | `validator` | Organisation | 2 |
| Administrateur d'organisation | `org_admin` | Organisation | 1 |
| Supervision centrale | `central_supervisor` | Plateforme, **sans contenu privé** | 1 |
| Exploitant technique | `platform_operator` | Plateforme, **sans contenu privé** | 1 |

**Membre de Kimoko** : toute personne qui a un compte (`app_user`), quel que soit son rôle. À distinguer de **membre de l'organisation** (`membership`), qui désigne le rattachement à une organisation et porte les rôles ci-dessus. « Chercheur » est un terme descriptif, pas un rôle de permission.

### 2.5 Immersions et immergés (phase 2)

| Terme (FR, interface) | Identifiant | Définition |
|---|---|---|
| Immergé | `immersion_participant` (une ligne par immergé) | Personne qui participe à une immersion. **Uniquement** dans ce sens : jamais synonyme de membre ou d'utilisateur |
| Initiateur | `immersion_role = initiator` | Crée et configure l'immersion |
| Participant | `immersion_role = participant` | Explore, répond, contribue, vote pour prioriser des pistes |
| Chercheur | `immersion_role = researcher` | Ajoute sources, analyses, hypothèses |
| Encadreur | `immersion_role = mentor` | Pose des questions, oriente |
| Validateur | `immersion_role = validator` | Examine et valide les contributions (distinct du rôle d'organisation `validator`, qui valide les connaissances) |
| Observateur | `immersion_role = observer` | Consulte sans modifier |

Formulations d'interface : Créer une immersion · Rejoindre une immersion · Inviter des immergés · Mes immersions · Immersion en cours · Immersion en pause · Immersion collaborative · « 12 immergés participent » · Clore l'immersion · Produire la synthèse · Transformer une piste en hypothèse.

### 2.6 Connaissances, immersion et laboratoire (phases 2–3)

| Terme (FR, interface) | Identifiant | Définition |
|---|---|---|
| Patrimoine de connaissances | module `knowledge` | Ensemble des connaissances reliées tirées des pages archivées |
| Fiche de connaissance | `entity_sheet` | Synthèse d'une personne, d'un lieu, d'un événement, d'un concept ou d'une institution, fondée uniquement sur des sources accessibles |
| Relation | `passage_relation`, `entity_relation` | Lien justifié entre deux passages ou deux entités |
| Piste | `lead` | Direction de recherche proposée par l'IA ou un immergé ; une piste n'est pas une connaissance |
| Confrontation | `confrontation` (l'endpoint réservé « l'autre aspect » reste `other-side`) | Mise en regard de points de vue ou de sources divergents |
| Connaissance validée | `validation_level = validated` | Contenu validé par des personnes habilitées |
| Transmission | module `transmission` | Parcours pédagogiques et ressources de transmission |
| Veille | module `watch` | Surveillance de sujets et alertes |
| Laboratoire | module `laboratory` | Cycle intuition → idée → hypothèse → protocole → résultat → connaissance validée |

---

## 3. Contextes métier

Chaque contexte métier correspond à un module (voir `ARCHITECTURE.md` §4). Un terme peut être vu sous un angle différent selon le contexte, mais il garde le même nom.

```mermaid
flowchart LR
  ID[Identité<br/>identity]
  PR[Provenance<br/>sources, statuts, consentements]
  DOC[Documents<br/>brouillons]
  ARC[Archivage<br/>scellement, import, erratum, retrait]
  ING[Traitements<br/>OCR, transcription, dérivés]
  SEA[Recherche]
  PUB[Publication<br/>et portail]
  ADM[Administration<br/>journal, intégrité]
  KN[Connaissances — ph. 2]
  IM[Immersion — ph. 2]
  ID --> DOC
  PR --> DOC
  DOC --> ARC
  ARC -- PageArchived --> ING
  ARC -- PageArchived --> PUB
  ING -- texte --> SEA
  PR --> PUB
  ARC -- PageArchived --> KN
  KN --> IM
```

| Contexte | Vision de la page |
|---|---|
| Documents | Un brouillon qu'on écrit, réordonne, enrichit de blocs et de sources |
| Archivage | Un objet qu'on scelle une fois, avec son manifeste et son empreinte |
| Traitements | Une source de texte et de positions à reconnaître (dérivés) |
| Recherche | Un texte à indexer, filtré par les droits |
| Publication | Un élément de périmètre à contrôler, puis une page publique |
| Connaissances (ph. 2) | Un gisement de passages, d'entités et de relations |

---

## 4. Règles fondatrices R1–R21

Règles du document global (toutes ✅ sauf mention « proposition », que le dossier technique a retenues). La colonne « Garantie » renvoie aux invariants (`CLAUDE.md` §3) et aux sections de ce document.

### 4.1 Pages

| N° | Règle | Garantie |
|---|---|---|
| **R1** | Une page en construction est modifiable et visible **uniquement** par son auteur (et ses contributeurs invités). | §10 ; filtre de droits |
| **R2** | Archiver une page la scelle : contenu figé, empreinte SHA-256, horodatage, identité de la personne qui archive. **Irréversible.** | INV-1 ; §9.6 |
| **R3** | Une page archivée ne peut être ni modifiée, ni remplacée, ni supprimée. Une erreur se corrige par une **page d'erratum** ajoutée en fin de document, avec un renvoi affiché à côté de la page concernée. | INV-1 ; §9.9 ; exception H-02 (§9.17) |
| **R4** | Chaque page archivée existe physiquement : fichier, métadonnées, texte reconnu (OCR ou transcription). | §5.5, §5.7 |
| **R5** | Contrôles avant archivage : titre, date ou mention « non datée », auteur, source ou acceptation de « Non sourcé », droits et consentements (personnes photographiées, savoirs communautaires). **Aperçu exact** et confirmation « Cette page deviendra définitive ». | §9.5 |
| **R6** | Une page archivée garde son numéro pour toujours : citation stable. | INV-2 |

### 4.2 Documents

| N° | Règle | Garantie |
|---|---|---|
| **R7** | Les pages s'ajoutent **uniquement à la fin** d'un document non scellé. L'ordre des pages archivées est définitif ; les pages en construction peuvent être réordonnées entre elles, après la dernière page archivée. | §9.3, §9.4 ; H-07 |
| **R8** | L'état du document **découle** de ses pages. | §6.2 |
| **R9** | Sceller un document est réservé à l'auteur (ou à un responsable pour un fonds institutionnel), avec **confirmation forte**. Avant le scellement, chaque page en construction est archivée ou supprimée. | INV-10 ; §9.8 |

### 4.3 Import

| N° | Règle | Garantie |
|---|---|---|
| **R10** | Importer un fichier crée un document lié à ce fichier. | §9.10 |
| **R11** | Le fichier est converti en représentation archivable (PDF/A ou images paginées), que l'auteur **vérifie page par page et accepte**. | §9.10 |
| **R12** | À l'acceptation, chaque page devient une page archivée, donc scellée. L'original et la représentation sont conservés séparément, chacun avec son empreinte, avec l'identification du moteur de conversion. | §9.10 |
| **R13** | Tant qu'il n'est pas scellé, un document importé peut recevoir de nouvelles pages à la fin, chacune créée physiquement ✅. | §9.3 |

### 4.4 Publication

| N° | Règle | Garantie |
|---|---|---|
| **R14** | **Rien n'est public par défaut.** Seul le contenu archivé peut être publié, du document entier jusqu'au bloc. | INV-3 ; §9.11 |
| **R15** | Autoriser « le document entier » inclut automatiquement les pages archivées plus tard, sauf choix contraire de l'auteur ✅. | §9.14 ; H-03 |
| **R16** | La version publique est produite à part (copie publique séparée, texte et index publics distincts, API publique distincte) ✅. Une page archivée ne changeant plus, sa copie publique se génère une seule fois ; si la page entière est publiée, on réutilise son fichier archivé. | §9.13 |
| **R17** | Chaque autorisation, suspension, retrait ou expiration est historisé. | `publication_history` + journal |

### 4.5 Traçabilité et sécurité (transversales dès le noyau ✅)

| N° | Règle | Garantie |
|---|---|---|
| **R18** | Chaque bloc peut porter une ou plusieurs sources ; un bloc publié sans source affiche « Non sourcé ». | INV-8 ; §8 |
| **R19** | Le modèle prévoit dès maintenant le statut, l'origine, le niveau de validation et le type de source, même si l'interface reste simple. | §7 |
| **R20** | Toute opération est inscrite dans un journal en ajout seul, où chaque entrée contient l'empreinte de la précédente. | INV-6 ; §12 |
| **R21** | Les autorisations s'appliquent avant toute recherche, tout affichage et tout traitement automatique, y compris l'envoi à une IA. Les données de chaque organisation sont strictement isolées. | INV-4, INV-5, INV-9 ; §10 |

### 4.6 Principes de gouvernance de la publication ✅

- La publication est un **domaine métier autonome**, pas un indicateur « public ».
- Le **droit de publier est distinct du droit de lire**.
- **Qui autorise** : l'auteur, dans le cadre de son organisation.
- **Contrôle** : automatique, avant toute mise en ligne ; les contrôles **ne remplacent pas** la responsabilité de celui qui autorise.
- Un visiteur ne peut **jamais** obtenir un extrait d'une page privée, même indirectement.
- L'administration centrale n'a **aucun accès implicite** aux fonds privés.
- Une publication référence des **pages archivées précises** : l'immutabilité est garantie sans gestion de versions.
- L'organisation principale publie ses propres documents comme n'importe quelle organisation.

---

## 5. Entités et agrégats de la phase 1

Un **agrégat** est un ensemble d'objets modifiés ensemble, dans une même transaction, par l'intermédiaire de sa racine. Les attributs listés sont les attributs **métier** ; la liste complète des colonnes et contraintes est dans `DATABASE_DESIGN.md`.

### 5.1 Vue d'ensemble

```mermaid
erDiagram
  ORGANIZATION ||--o{ MEMBERSHIP : "a pour membres"
  APP_USER ||--o{ MEMBERSHIP : "adhère"
  ORGANIZATION ||--o{ DOCUMENT : "possède"
  DOCUMENT ||--o{ DOCUMENT_MEMBER : "invite"
  DOCUMENT ||--o{ PAGE : "contient"
  DOCUMENT |o--o| DOCUMENT : "est la suite de"
  DOCUMENT ||--o| IMPORTED_FILE : "créé depuis"
  PAGE ||--o{ BLOCK : "contient"
  PAGE ||--o| PAGE_SEAL : "scellée par"
  PAGE |o--o| PAGE : "corrige (erratum)"
  PAGE ||--o{ PAGE_TEXT : "texte reconnu"
  PAGE ||--o| PAGE_WITHDRAWAL : "retrait exceptionnel"
  BLOCK }o--o{ SOURCE : "cite"
  SOURCE }o--o| PAGE : "renvoie à une page archivée"
  PAGE ||--o{ CONSENT : "requiert"
  BLOCK ||--o{ CONSENT : "requiert"
  DOCUMENT ||--o{ PUBLICATION_REQUEST : "fait l'objet de"
  PUBLICATION_REQUEST ||--o{ PUBLICATION_SCOPE_ITEM : "périmètre"
  PUBLICATION_REQUEST ||--o{ PUBLICATION_AUTHORIZATION : "autorisée par"
  PUBLICATION_REQUEST ||--o{ PUBLICATION_CHECK_RUN : "contrôlée par"
  PUBLICATION_REQUEST ||--o| PUBLICATION : "aboutit à"
  PUBLICATION ||--o{ PUBLICATION_PAGE : "comprend"
  PUBLICATION_PAGE }o--|| PAGE : "page source"
```

| Agrégat (racine) | Contient | Module |
|---|---|---|
| Organisation | paramètres, profil public | `identity` |
| Utilisateur | adhésions, rôles par organisation, rôles de plateforme | `identity` |
| **Document** | invitations (`document_member`), compteur de numéros | `documents` |
| **Page** | blocs, liens bloc–source, sceau, clé de page | `documents` (brouillon) / `archiving` (scellement) |
| Source | type, indicateurs | `provenance` |
| Consentement | preuve | `provenance` |
| Import | aperçus par page | `archiving` |
| Retrait de page | approbations | `archiving` |
| Fichier | — | `storage` |
| Texte reconnu | — | `ingestion` |
| **Demande de publication** | périmètre, autorisations, campagnes, résultats | `publication` |
| **Publication** | pages publiées, copies publiques, historique | `publication` |
| Signalement | — | `publication` |
| Entrée de journal | — | `core.audit` |

### 5.2 Organisation, utilisateur, rôles

**Organisation** — `slug` (unique, stable), nom, pays d'hébergement, paramètres (§14), profil public (présentation sur le portail), indicateur d'organisation principale.

Règles :
- Il existe **exactement une** organisation principale.
- Tout utilisateur qui se connecte sans adhésion est rattaché à l'organisation principale avec le rôle `visitor` ✅.
- Un utilisateur peut être membre de plusieurs organisations ; il agit toujours dans **une** organisation active à la fois.
- Les rôles sont **par organisation** ; `guest_contributor` est **par document** ; `central_supervisor` et `platform_operator` sont **de plateforme** et ne donnent accès à **aucun** contenu privé.

**Utilisateur** — identité (liée au fournisseur d'identité), nom affiché, e-mail, ORCID facultatif, langue. Un utilisateur désactivé conserve son historique (il reste auteur de ce qu'il a archivé).

### 5.3 Document

| Attribut métier | Identifiant | Règles |
|---|---|---|
| Titre, description | `title`, `description` | Titre obligatoire (1 à 500 caractères). |
| Identifiant lisible | `slug` | Unique dans l'organisation ; sert à la citation ; **ne change plus** dès qu'une page est archivée 🔷 DOM-01. |
| Auteur | `author_id` | Utilisateur responsable du document. |
| Fonds institutionnel | `is_institutional` | Étend aux archivistes et administrateurs le droit d'archiver, sceller et autoriser. |
| Origine | `origin` | `direct` ou `import`. |
| État | `state` | **Dérivé** des pages (R8), jamais saisi. |
| Visibilité interne | `internal_visibility` | `org` (défaut) ou `restricted` (auteur, invités, archivistes) (H-21). |
| Langue, catégorie, type | `language`, `category`, `doc_type` | Filtres du portail. |
| Suite de | `continues_document_id` | H-10 ; seulement vers un document de la même organisation 🔷 DOM-02. |
| Prochain numéro | `next_page_number` | Compteur strictement croissant (INV-2). |
| Scellement | `sealed_at`, `sealed_by` | Renseignés une seule fois. |

Invariants : un document scellé ne reçoit plus de page (INV-10) ; un document scellé n'a aucune page en construction ; le slug est stable après la première page archivée.

### 5.4 Page

| Attribut métier | Identifiant | Règles |
|---|---|---|
| État | `state` | `draft` → `archived` → (`withdrawn`). |
| Numéro | `number` | Vide tant que `draft` ; attribué à l'archivage ; définitif. |
| Position de brouillon | `draft_position` | Ordre parmi les brouillons ; vidé à l'archivage. |
| Titre | `title` | Obligatoire pour archiver (R5). |
| Date | `page_date_start`, `page_date_end`, `date_precision` | `day`, `month`, `year`, `decade` ou `undated` ; une date (ou « non datée ») est obligatoire pour archiver (R5). |
| Auteur du contenu | `author_label` | Peut différer de l'utilisateur (« Collecte communautaire ») ; obligatoire pour archiver (R5). |
| Section | `section_label` | Libre, visuel (H-07). |
| « Non sourcé » accepté | `unsourced_accepted` | Acceptation explicite, au niveau de la page, que des blocs restent sans source (R5). |
| Page corrigée | `corrects_page_id` | Fait de la page une page d'erratum (R3). |
| Représentation archivable | `archival_file_id` | Obligatoire une fois archivée. |
| Empreintes | `draft_hash`, `sealed_hash` | `draft_hash` lie l'aperçu à la confirmation ; `sealed_hash` = empreinte du manifeste. |
| Archivage | `archived_at`, `archived_by` | Obligatoires une fois archivée. |

Invariants :
- Une page `archived` ou `withdrawn` a un numéro, un sceau, une représentation archivable, une date et un auteur d'archivage.
- Aucune donnée scellée d'une page non `draft` ne change (INV-1). Seule transition permise : `archived → withdrawn` (H-02).
- Les pages s'ajoutent à la fin ; aucune page en construction n'est placée avant une page archivée (R7).
- Une page d'erratum corrige une page **archivée du même document** 🔷 DOM-03.

### 5.5 Bloc

| Attribut métier | Identifiant | Règles |
|---|---|---|
| Position | `position` | Ordre dans la page. |
| Type | `type` | `text` (contenu riche + texte brut recalculé par le serveur), `image`, `pdf`, `audio` (fichier obligatoire). |
| Fichier | `file_id` | Fichier **sain** (`clean`) de la même organisation. |
| Légende | `caption` | Facultative. |
| Langue | `language` | Code BCP 47 (H-16). |
| Statut, origine, validation | `status`, `origin`, `validation_level` | §7. |
| Sensibilité | `sensitivity` | §8.3. |
| Sources | via `block_source` | §8.1. |

Invariants :
- Un bloc d'une page non `draft` est immuable **sauf** son statut et son niveau de validation, qui évoluent indépendamment du scellement ✅ (« une hypothèse scellée reste une hypothèse ») et ne font pas partie du manifeste ; chaque changement est tracé (§7.4).
- Les sources d'un bloc archivé ne changent plus ; l'ajout ultérieur de source passera par une **annotation de source** datée et attribuée (H-22, phase 2).
- Un bloc PDF est conservé tel quel et affiché comme **une seule** page de la plateforme (H-19).

### 5.6 Sceau et manifeste

Le **manifeste** est un document canonique (JSON RFC 8785) qui décrit la page scellée : organisation, document, métadonnées de page (numéro, titre, date, auteur, section, page corrigée, acceptation de « Non sourcé »), pour chaque bloc son type, sa langue, sa sensibilité, l'empreinte de son contenu ou de son fichier et ses sources, l'empreinte de la représentation archivable, l'original importé éventuel, les consentements (avec l'empreinte de leur preuve), la date et l'auteur du scellement, les versions logicielles (ADR 0035).

Ce qui est **dans** le manifeste ne peut plus changer. Ce qui en est **exclu** par conception : le statut et le niveau de validation des blocs, le texte reconnu (dérivé, H-20), les publications.

Le **sceau** enregistre : le manifeste, son empreinte (= `page.sealed_hash`), l'algorithme, la date, l'auteur, l'entrée de journal correspondante, et (phase 2) le jeton d'horodatage qualifié (H-17).

### 5.7 Fichiers et représentations

Une page stockée comprend (§2.7 du document global) :

| Dans l'espace privé (toujours) | Fait foi ? | Dans l'espace public (si publiée) |
|---|---|---|
| Original (fichier importé tel quel, s'il existe) | **Oui** | Copie publique : uniquement les blocs autorisés |
| Représentation archivable (PDF/A ou image), avec empreinte | **Oui** | Copie de présentation : version légère et miniature |
| Copie de présentation (version légère, régénérable) | Non | Texte public : OCR limité aux blocs publiés |
| Texte reconnu avec position de chaque mot | Non | Métadonnées publiques autorisées |
| Métadonnées : titre, date, auteur, sources, statut, consentements, empreintes | Oui (celles du manifeste) | Empreinte de la copie publique et historique |

Règles : les empreintes sont calculées sur le contenu **en clair** ; un fichier n'est utilisable qu'après vérification (taille, empreinte annoncée = calculée, type réel, antivirus) ; un fichier archivé n'est écrit qu'une fois et n'est jamais écrasé.

### 5.8 Texte reconnu

Une ligne par bloc et par moteur (`engine`, `engine_version`), une seule « courante ». Relancer un OCR (meilleur moteur) crée une nouvelle version et ne touche jamais la page scellée. Porte un score de qualité (confiance moyenne) qui alimente la file de reprise.

### 5.9 Import

Attributs : document créé, fichier original et son format, représentation archivable globale, moteur de conversion (versions exactes), état (§6.3), nombre de pages, erreur éventuelle, acceptation (par, le). Un **aperçu par page** (`import_page_preview`) porte la représentation de la page, sa miniature et un indicateur « revue ».

Découpage : un fichier bureautique ou PDF donne autant de pages que de pages PDF (H-19) ; une image donne une page ; une archive d'images donne une page par image.

### 5.10 Retrait exceptionnel de page (H-02)

Attributs : page, motif (`legal_obligation`, `personal_data`, `sacred_knowledge`), justification, **mention publique** (texte affiché à la place de la page), demandeur, approbation de l'administrateur, approbation de l'archiviste, date d'exécution, effacement cryptographique demandé (oui/non).

Règles : deux approbateurs **distincts** (`org_admin` et `archivist`), différents du demandeur quand c'est possible ; le numéro reste réservé ; la mention « Page retirée le JJ/MM/AAAA — motif : … » reste visible à sa place ; l'empreinte et le journal sont conservés ; le contenu est mis en **quarantaine** (lisible par les seuls approbateurs) ; toute publication de la page est retirée ; la destruction, si elle est imposée, se fait uniquement par effacement cryptographique.

Cycle d'une demande (E12.4a, ADR 0088) : `awaiting_approvals` → `approved` (les deux sièges remplis) → `executed` ; depuis E12.4b (ADR 0089), la seconde approbation exécute dans sa transaction, l'état `approved` ne dure donc pas ; `cancelled` à tout moment avant l'exécution, par le demandeur ou l'administrateur. L'état se déduit des dates. Pas de DPO en phase 1 : les deux sièges sont `org_admin` et `archivist` (écart à H-02, qui citait « archiviste ou DPO »). « Quand c'est possible » (décision B) : le demandeur ne remplit un siège que si aucun autre membre actif de l'organisation n'a le rôle de ce siège ; l'approbation est alors journalisée avec `requester_approved: true`. Annuler une demande est journalisé (`PAGE_WITHDRAWAL_CANCELLED`).

### 5.11 Demande de publication et publication

**Demande de publication** — document, état (§6.4), demandeur, titre et description publics, conditions de téléchargement (`view_only`, `download_allowed`), licence ou droits de diffusion, date d'expiration éventuelle, inclusion des pages futures (défaut : oui ✅).

**Élément de périmètre** — type (`document`, `page`, `block`), cible, indicateur d'exclusion (pour exclure une page ou un bloc d'un périmètre plus large).

**Autorisation** — auteur, rôle au moment de l'autorisation, date, **version de la déclaration de responsabilité acceptée** (acceptation obligatoire).

**Règle de contrôle** — code, version, famille (`integrity`, `scope`, `security`, `privacy`, `hidden_metadata`, `quality`, `identification`, `consent`, `sources`), gravité (`blocking`, `warning`, `info`), active, paramètres ; globale ou propre à une organisation.

**Campagne et résultats** — chaque résultat conserve la règle et sa version, la cible, l'issue, la gravité, les détails, la preuve éventuelle et, s'il y a lieu, la **décision humaine** (qui, pourquoi) qui lève un `uncertain`.

**Publication** — identifiant public (slug), état (§6.5), date de publication, expiration, conditions de téléchargement.

**Page publiée** — page archivée source, **numéro public = numéro de la page archivée**, blocs inclus (vide = page entière), empreinte de la copie publique, dates de publication et de retrait.

**Copie publique** — fichiers publics (`public_copy`, `light_copy`, `thumbnail`, `public_text`), empreinte, format, nombre de pages, réutilisation ou non du fichier archivé (R16).

**Signalement** — publication, page éventuelle, motif (`illegal`, `personal_data`, `rights`, `error`, `other`), message, contact facultatif, traitement (par, le, résolution).

### 5.12 Entrée de journal

Chaîne (par organisation, plus une chaîne `platform`), numéro de séquence strictement croissant, date, organisation, acteur et son rôle, opération (§12), type et identifiant d'objet, détails (**jamais de contenu documentaire**), empreinte de l'entrée précédente, empreinte de l'entrée.

---

## 6. Machines à états

Les transitions non listées sont **interdites**. Toute transition est faite par un service, journalisée, et, quand elle est listée en §11, émet un événement.

### 6.1 Page

```mermaid
stateDiagram-v2
  [*] --> draft : créer (à la fin du document)
  draft --> draft : modifier, réordonner
  draft --> [*] : supprimer (brouillon uniquement)
  draft --> archived : archiver (R2) — irréversible
  archived --> withdrawn : retrait exceptionnel (H-02, double validation)
```

| Transition | Qui | Conditions principales |
|---|---|---|
| créer | auteur, invité, (archiviste / admin sur fonds institutionnel 🔷 DOM-04) | Document non scellé |
| modifier, réordonner | auteur, invités | Page `draft` ; version à jour (verrou optimiste) |
| supprimer | auteur, invités 🔷 DOM-05 | Page `draft` |
| archiver | auteur ; archiviste ou admin sur fonds institutionnel | §9.6 |
| retirer | exécution après double approbation | §9.17 |

### 6.2 Document (dérivé, R8)

```mermaid
stateDiagram-v2
  [*] --> in_construction
  in_construction --> archived : 1re page archivée
  archived --> sealed : sceller (aucun brouillon restant)
```

L'état est **calculé** : `sealed` si scellé ; sinon `archived` si au moins une page est `archived` ou `withdrawn` ; sinon `in_construction`. Un document en construction ne peut pas être scellé (il faut au moins une page archivée) 🔷 DOM-06.

### 6.3 Import

```mermaid
stateDiagram-v2
  [*] --> uploaded
  uploaded --> scanning : vérification
  scanning --> failed : infecté, type interdit, empreinte différente
  scanning --> converting
  converting --> awaiting_review : conversion réussie (représentations + aperçus)
  converting --> failed : erreur de conversion
  awaiting_review --> accepting : toutes les pages revues + acceptation
  awaiting_review --> rejected : abandon
  accepting --> accepted : toutes les pages archivées
  accepting --> failed : échec de l'archivage d'une page (les pages déjà archivées le restent)
```

`failed`, `accepted` et `rejected` sont terminaux. Un import en échec peut être relancé en créant un nouvel import. L'état `accepting` (E7.1, ADR 0047) est celui de l'acceptation asynchrone (API-15) ; il ne figurait pas dans la première version de ce diagramme. Un document n'a qu'un import *en cours* à la fois ; les imports terminés peuvent se succéder (R13).

### 6.4 Demande de publication

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> awaiting_authorization : soumettre
  draft --> cancelled
  awaiting_authorization --> authorized : autoriser (déclaration acceptée)
  awaiting_authorization --> cancelled
  authorized --> checking : campagne de contrôles
  checking --> needs_correction : une règle bloquante ≠ passed
  checking --> rejected : règle de rejet définitif (sacré, virus)
  checking --> ready : toutes les règles bloquantes = passed
  needs_correction --> checking : nouveau contrôle, ou décision humaine sur un uncertain
  needs_correction --> cancelled
  ready --> published : copie publique générée et indexée
  published --> suspended : modération
  suspended --> published : reprise
  published --> withdrawn : retrait
  published --> expired : date d'expiration atteinte
  suspended --> withdrawn
```

Règles :
- L'auteur peut soumettre et autoriser dans le même geste (« Publier ») ; les deux transitions restent distinctes et journalisées.
- `rejected`, `withdrawn`, `expired`, `cancelled` sont terminaux. Republier = nouvelle demande.
- `needs_correction → cancelled` : précision 🔷 DOM-07 (abandon d'une demande bloquée).
- Pour une page future (H-03), un échec ne fait passer en `needs_correction` **que pour cette page** ; les pages déjà publiées restent publiées. Réalisation (E11.7a, ADR 0079) : la demande reste `published` (aucune transition `published → needs_correction`) ; l'état « à corriger » de la page est porté par sa campagne, l'entrée d'historique `CHECK_FAILED` et la notification `publication_needs_correction`.

### 6.5 Publication

`published` ⇄ `suspended` ; `published` / `suspended` → `withdrawn` ; `published` → `expired`. L'état de la publication suit celui de la demande à partir de `published`.

### 6.6 Niveau de validation (H-01)

```mermaid
stateDiagram-v2
  [*] --> proposed
  proposed --> under_review
  under_review --> validated
  under_review --> rejected
  validated --> contested
  contested --> validated
  contested --> rejected
  rejected --> under_review : réexamen par comité
```

Les transitions autorisées et le rôle requis sont des **données** (`validation_transition_rule`), pas du code. Valeurs initiales de la phase 1 🔷 DOM-08 :

| De | Vers | Rôle requis (phase 1) | Rôle ajouté en phase 2 |
|---|---|---|---|
| `proposed` | `under_review` | `author` (sur ses documents), `archivist` | `validator` |
| `under_review` | `validated` | `archivist` | `validator` |
| `under_review` | `rejected` | `archivist` | `validator` |
| `validated` | `contested` | `archivist` | tout membre authentifié **avec une source** (contestation) |
| `contested` | `validated` / `rejected` | `archivist` | comité |
| `rejected` | `under_review` | `archivist` (réexamen) | comité |

Règles absolues : **l'IA n'effectue jamais de transition** (`AI_CANNOT_VALIDATE`) ; un validateur ne valide jamais sa propre contribution (phase 2) ; toute transition exige une **raison** écrite.

### 6.7 Issue d'un contrôle

| Issue | Sens | Compte comme réussite ? |
|---|---|---|
| `passed` | Le contrôle a été exécuté et la condition est remplie | **Oui** |
| `failed` | Exécuté, condition non remplie | Non |
| `uncertain` | Exécuté, résultat non concluant (ex. donnée personnelle probable) | **Non** (INV-11) ; peut être levé par une décision humaine tracée |
| `error` | Le contrôle n'a pas pu s'exécuter | **Non** |
| `skipped` | Le contrôle n'a pas été exécuté (ex. non disponible en phase 1) | **Non** |

Une demande est prête (`ready`) si et seulement si **toutes les règles bloquantes actives** ont l'issue `passed` (ou un `uncertain` levé par une décision humaine habilitée).

### 6.8 Consentement

Un consentement est **valide** à une date si : il n'est pas révoqué, il n'est pas expiré, et sa portée couvre l'usage (`archive_only` couvre l'archivage ; `archive_and_publish` couvre archivage et publication ; `educational_use` couvre l'usage pédagogique, phase 3). La révocation est un événement (`ConsentRevoked`) qui entraîne le retrait des pages concernées de leurs publications ; elle ne modifie pas la page archivée. Réalisation (E12.3, ADR 0087) : un consentement sur un bloc retire toute la page ; une publication `suspended` n'est changée que côté privé ; une publication qui n'a plus de page est retirée par le système (`system:consent-revocation`) ; aucune mention publique au numéro retiré.

---

## 7. Le triplet de confiance : statut, origine, validation

### 7.1 Principe

Chaque contenu affiché (bloc en phase 1 ; entité, relation, contribution, idée en phases 2+) porte trois attributs **indépendants**, toujours affichés ensemble (composant `<ContentBadges>`) :

| Attribut | Question à laquelle il répond | Qui le fixe |
|---|---|---|
| Statut | « Qu'est-ce que c'est ? » (fait, interprétation, hypothèse…) | L'auteur ; l'IA peut **proposer** |
| Origine | « Qui l'a produit ? » | Le système (selon le créateur), jamais modifiable à la main vers `human` |
| Niveau de validation | « Qui l'a examiné ? » | Les rôles habilités (§6.6), jamais l'IA |

### 7.2 Valeurs par défaut

| Contenu | Statut | Origine | Validation |
|---|---|---|---|
| Bloc saisi par une personne | `documented_fact` | `human` | `proposed` |
| Contenu produit par l'IA (phase 2) | proposé par l'IA, jamais `documented_fact` sans source vers une page archivée | `ai` | `proposed` |
| Contenu IA retouché par une personne | inchangé | `human_ai` | `proposed` |

### 7.3 Règles

1. **L'IA ne valide jamais** ✅ : aucun contenu d'origine `ai` n'atteint `validated` sans un validateur humain identifié (INV-7).
2. Un contenu d'origine `ai` ou `human_ai` ne peut avoir le statut `documented_fact` que s'il cite au moins une source qui renvoie à une **page archivée** de la plateforme (INV-7).
3. L'auteur peut fixer `documented_fact` sur un bloc qu'il a saisi ; sans source, ce bloc s'affiche « Non sourcé » (§8.2).
4. Statut et validation **évoluent après l'archivage** sans toucher au sceau ; l'origine, elle, est scellée.
5. Tout changement de statut, d'origine ou de validation exige une **raison**, est enregistré (`status_change`) et journalisé (`STATUS_CHANGED`).
6. Les votes (phase 3) servent **uniquement à prioriser** des pistes, jamais à valider ✅.

### 7.4 Ce qui est scellé, ce qui évolue

| Élément | Scellé à l'archivage | Peut évoluer ensuite |
|---|---|---|
| Contenu des blocs, fichiers, représentation archivable | ✔ | — |
| Métadonnées de page (titre, date, auteur, section, erratum, « Non sourcé » accepté) | ✔ | — |
| Sources des blocs (liste) | ✔ | Annotation de source (H-22, phase 2) |
| Consentements enregistrés à l'archivage | ✔ (référencés dans le manifeste) | Révocation (n'altère pas la page) |
| Statut, niveau de validation | — | ✔ (tracé) |
| Type de source (confirmation par l'archiviste) | — | ✔ (tracé) |
| Texte reconnu, dérivés | — | ✔ (nouvelle version) |
| Publications | — | ✔ |

---

## 8. Sources, « Non sourcé » et consentements

### 8.1 Sources

- Un bloc peut citer **plusieurs** sources, chacune avec un **localisateur** facultatif (page, chapitre, minute d'un enregistrement).
- Une source a un **type** (typologie ✅), une référence lisible, une référence structurée facultative (CSL-JSON, pour exports RIS / BibTeX), un lien facultatif, un renvoi facultatif vers une **page archivée** de la plateforme (avec passage localisé), et des indicateurs factuels.
- **Attribution du type** ✅ : l'auteur propose à l'archivage ; un archiviste (ou un validateur en phase 2) confirme (`SOURCE_TYPE_CONFIRMED`). Les compteurs de corroboration et de contradiction sont calculés en phase 2 à partir des relations validées.
- Pas de note de fiabilité : la **fiabilité** (typologie, indicateurs) reste distincte de la **pertinence** ✅.

### 8.2 « Non sourcé »

- Un bloc est **non sourcé** s'il n'a aucune source (et, en phase 2, aucune annotation de source).
- **À l'archivage** (R5) : chaque bloc a au moins une source, **ou** la page porte l'acceptation explicite de « Non sourcé » (`unsourced_accepted`).
- **À l'affichage** (privé comme public) : tout bloc non sourcé affiche « Non sourcé » (composant `<Unsourced>`).
- **À la publication** : l'indicateur `is_unsourced` est calculé à la génération de la copie publique (INV-8) ; un bloc non sourcé **reste publiable** ✅ avec cette mention.
- **IA (phase 2)** : toute affirmation sans citation valide est marquée « Non sourcé » ; une référence inventée est supprimée et signalée.

### 8.3 Sensibilité et consentements

| Sensibilité | Archivage | Publication |
|---|---|---|
| `none` | Libre | Contrôles standard |
| `personal_data` | Libre | Contrôle de confidentialité (`privacy.pii`) |
| `identifiable_person` | **Consentement requis** (déclaration de l'auteur, H-11) | Consentement de portée `archive_and_publish` valide |
| `community_knowledge` | **Consentement requis** avec **pièce justificative** (H-11, principes CARE) | Consentement `archive_and_publish` valide avec preuve |
| `restricted` | Libre | **Jamais** publiable |
| `sacred` | Seulement **à la demande de la communauté** : case explicite + consentement `community_fpic` de portée `archive_only` | **Jamais** publiable (INV-12), rejet définitif |

Règles :
- Le consentement est réglé **avant l'archivage** ✅ (une page archivée est définitive et peut devenir publique).
- Un consentement `community_fpic` exige toujours une preuve.
- Le nom d'une personne concernée par un consentement est une donnée protégée (chiffrée).
- Une étiquette de type Local Contexts (TK/BC) peut accompagner un consentement communautaire.

---

## 9. Cas d'usage : préconditions, effets, erreurs

Format : **Qui** (permission) · **Préconditions** · **Effets** (dans une transaction sauf mention) · **Journal / événement** · **Erreurs**. Les droits détaillés sont dans `SECURITY_MODEL.md` ; les contrats HTTP dans `API_SPECIFICATION.md`. Toute ressource inaccessible produit `NOT_FOUND`.

### 9.1 Créer un document (P1)

- **Qui** : `document.create` (author, archivist, org_admin).
- **Préconditions** : titre valide ; slug libre dans l'organisation (proposé à partir du titre).
- **Effets** : document `in_construction`, `origin=direct`, `next_page_number=1`, créateur = auteur.
- **Journal** : `DOCUMENT_CREATED`.

### 9.2 Modifier un document

- **Qui** : auteur ; org_admin pour un fonds institutionnel.
- **Préconditions** : document non scellé ; le slug ne peut plus changer après la première page archivée (DOM-01).
- **Journal** : `DOCUMENT_UPDATED`. **Erreurs** : `DOCUMENT_SEALED`.

### 9.3 Ajouter une page (P2, R7, R13)

- **Qui** : `page.draft.write` (auteur, invités).
- **Préconditions** : document **non scellé**.
- **Effets** : page `draft` placée **en fin** des brouillons (`draft_position` = max + 1) ; blocs facultatifs à la création.
- **Journal** : `PAGE_CREATED`. **Erreurs** : `DOCUMENT_SEALED`.

### 9.4 Modifier, réordonner, supprimer un brouillon (H-07)

- **Qui** : auteur, invités.
- **Préconditions** : page `draft` ; version à jour (sinon conflit de version, l'interface propose de recharger) ; les fichiers de blocs sont sains et de la même organisation.
- **Effets** : contenu des blocs (le texte brut est recalculé côté serveur), sources, sensibilité, statut, consentements, métadonnées ; réordonnancement **parmi les brouillons seulement** ; suppression d'un brouillon (et de ses blocs).
- **Journal** : `PAGE_DRAFT_UPDATED`, `PAGE_DELETED_DRAFT`. **Erreurs** : `PAGE_SEALED` (page non `draft`), conflit de version.

### 9.5 Prévisualiser l'archivage (R5)

- **Qui** : `page.archive`.
- **Préconditions** : page `draft` ; document non scellé.
- **Contrôles préalables** (liste fixe, tous doivent réussir pour obtenir un jeton) :

| Code | Vérifie |
|---|---|
| `title_present` | Titre non vide |
| `date_or_undated` | Date renseignée avec sa précision, ou « non datée » |
| `author_present` | Auteur du contenu renseigné |
| `source_or_unsourced_accepted` | Chaque bloc a une source, ou « Non sourcé » accepté pour la page |
| `rights_and_consents` | Consentements requis par la sensibilité de chaque bloc (§8.3), valides |
| `files_clean` | Tous les fichiers sains et de type autorisé |
| `at_least_one_block` | Au moins un bloc |

- **Effets** (sans écriture métier) : rendu exact de la **représentation archivable** (aperçu), validation PDF/A, calcul de l'empreinte du brouillon, émission d'un **jeton d'archivage** valable 15 minutes et lié à cette empreinte.
- **Erreurs** : `ARCHIVE_PRECHECK_FAILED` (avec la liste des contrôles en échec).

### 9.6 Archiver une page (P3, R2)

- **Qui** : `page.archive` (auteur ; archiviste ou admin sur fonds institutionnel). **Jamais** un contributeur invité (H-08). **Jamais** hors connexion.
- **Préconditions** : confirmation explicite « Cette page deviendra définitive » ; jeton valide ; le brouillon **n'a pas changé** depuis l'aperçu ; document non scellé.
- **Effets** :
  1. numéro définitif = prochain numéro du document ; le compteur avance ;
  2. fichiers et représentation archivable conservés dans l'archive immuable, chiffrés avec une clé propre à la page ;
  3. manifeste construit, empreinte de scellement calculée, sceau enregistré ;
  4. page `archived` avec date et auteur d'archivage ; position de brouillon vidée ;
  5. l'état du document est recalculé.
- **Après** (asynchrone) : texte reconnu, dérivés, indexation, publication des pages futures (H-03).
- **Journal** : `PAGE_ARCHIVED`. **Événement** : `PageArchived`.
- **Erreurs** : `ARCHIVE_TOKEN_INVALID`, `ARCHIVE_TOKEN_STALE`, `DOCUMENT_SEALED`, `PAGE_SEALED`.

**Archivage groupé** (H-07) : sélection de plusieurs brouillons, **une campagne de confirmation**, puis **une transaction par page**, dans l'ordre affiché ; l'échec d'une page n'annule pas les pages déjà archivées et arrête la suite.

### 9.7 Afficher une page archivée (P8, P10)

La page affiche : cadenas, numéro, date d'archivage, empreinte courte (`<SealBadge>`) ; ses blocs avec badges de confiance et « Non sourcé » ; ses sources ; le **renvoi d'erratum** s'il existe une page archivée qui la corrige ; la mention de retrait si elle est `withdrawn`. Lire un **original** privé est journalisé (`FILE_ACCESSED`).

### 9.8 Sceller un document (P6, R9)

- **Qui** : `document.seal` (auteur ; org_admin pour un fonds institutionnel).
- **Préconditions** : **aucune page en construction** (sinon la liste est renvoyée) ; au moins une page archivée (DOM-06) ; confirmation forte = saisie de « SCELLER » suivi du slug du document ; l'interface prévient que **plus aucune page, y compris un erratum, ne pourra être ajoutée** (DOM-09).
- **Effets** : document `sealed`, date et auteur du scellement ; « Ajouter une page » disparaît ; l'inclusion des pages futures des publications du document devient sans objet.
- **Journal** : `DOCUMENT_SEALED`. **Événement** : `DocumentSealed`.
- **Erreurs** : `DRAFT_PAGES_REMAIN`, `NO_ARCHIVED_PAGE`, `SEAL_CONFIRMATION_INVALID`, `IMPORT_IN_PROGRESS` (un import du document n'est pas terminé, ADR 0052), `DOCUMENT_SEALED`.

### 9.9 Corriger une erreur par un erratum (P7, R3, H-06)

- **Qui** : auteur, invités (pour préparer) ; l'archivage suit §9.6.
- **Préconditions** : la page à corriger est **archivée** et du **même document** (DOM-03) ; document non scellé (DOM-09).
- **Effets** : nouvelle page `draft` en fin de document, liée à la page corrigée ; elle suit le cycle normal. Le renvoi apparaît sur la page corrigée **dès que l'erratum est archivé**.
- **Journal** : `PAGE_ERRATUM_ADDED` (à l'archivage de l'erratum).

### 9.10 Importer un fichier (P4, R10–R12)

- **Qui** : `document.import` (author, archivist).
- **Étapes** : dépôt du fichier → vérification (empreinte, type réel, antivirus) → conversion en représentation archivable et aperçus par page → **revue page par page** par l'auteur → acceptation.
- **Préconditions de l'acceptation** : toutes les pages marquées revues ; conversion réussie.
- **Effets de l'acceptation** : document `origin=import` (créé au dépôt) ; pour chaque page convertie, dans l'ordre : création d'une page portant un bloc `pdf` ou `image` (la représentation de la page) puis **archivage** par la même règle que §9.6, la revue page par page tenant lieu d'aperçu ; l'original est conservé dans l'archive avec son empreinte et le moteur de conversion.
- **Ensuite** : le document peut recevoir de nouvelles pages à la fin tant qu'il n'est pas scellé (R13).
- **Journal** : `IMPORT_UPLOADED`, `IMPORT_PAGE_EDITED`, `IMPORT_PAGE_REVIEWED`, `IMPORT_ACCEPTED`, `IMPORT_ACCEPT_FAILED`, `IMPORT_REJECTED`, puis `PAGE_CREATED` et `PAGE_ARCHIVED` par page. **Événements** : `ImportUploaded`, `ImportConverted`, `ImportAccepted`, `PageArchived`.
- **Erreurs** : `UNSUPPORTED_MEDIA_TYPE`, `UPLOAD_HASH_MISMATCH`.

🔷 **DOM-10** — Les contrôles préalables de R5 (titre, date, auteur, sources, consentements) s'appliquent aussi aux pages importées : titre par défaut « {titre du document} — page {n} » modifiable pendant la revue, date « non datée » par défaut, auteur = auteur du document par défaut, « Non sourcé » accepté explicitement **pour l'ensemble de l'import** à l'acceptation, sensibilité `none` par défaut avec possibilité de la changer par page pendant la revue. L'acceptation est refusée si une page déclarée sensible n'a pas son consentement.

### 9.11 Demander et autoriser une publication (P5, R14, R15)

- **Qui** : `publication.request` (auteur sur ses documents seulement : décision du 22/12/2026, ADR 0058 ; la matrice §5.3 de SECURITY_MODEL donne `all` à l'archiviste, divergence à aligner) ; `publication.authorize` (auteur sur ses documents ✅, archiviste sur fonds institutionnel, org_admin).
- **Préconditions de la demande** : le périmètre ne contient que du **contenu archivé** (pages `archived`, blocs de pages `archived`) ; pas de page `withdrawn`.
- **Préconditions de l'autorisation** : acceptation de la **déclaration de responsabilité** dans sa version en vigueur ; licence ou droits de diffusion renseignés.
- **Effets** : demande `authorized` ; option pages futures fixée (défaut : oui pour un périmètre « document entier ») ; lancement de la campagne de contrôles.
- **Journal** : `PUBLICATION_REQUESTED`, `PUBLICATION_AUTHORIZED`. **Événement** : `PublicationAuthorized`.
- **Erreurs** : `SCOPE_NOT_ARCHIVED`, `PUBLICATION_INVALID_TRANSITION`.

### 9.12 Contrôler une publication (§3.4 du document global)

Règles de la phase 1 :

| Code | Famille | Gravité | Vérifie |
|---|---|---|---|
| `integrity.archived` | intégrité | bloquant | Toutes les pages du périmètre sont archivées |
| `integrity.hash` | intégrité | bloquant | Empreintes recalculées = empreintes enregistrées ; manifeste = empreinte de scellement |
| `scope.exact` | périmètre | bloquant | Le contenu généré correspond **exactement** au périmètre autorisé |
| `security.antivirus` | sécurité | bloquant, rejet | Fichiers publics sains |
| `security.formats` | sécurité | bloquant | Formats autorisés ; pas de contenu actif (JavaScript, macros) |
| `privacy.pii` | confidentialité | bloquant si confiance élevée, `uncertain` sinon | Données personnelles, numéros d'identité, téléphones, e-mails, coordonnées bancaires |
| `privacy.signatures` | confidentialité | avertissement | Signatures manuscrites (phase 2 ; `skipped` en phase 1) |
| `hidden_metadata.strip` | métadonnées cachées | bloquant | Aucune propriété, commentaire, annotation ou pièce jointe non autorisée dans la copie |
| `quality.legibility` | qualité | avertissement | Lisibilité, pages vides, erreurs de conversion |
| `identification.org_rights` | identification | bloquant | Organisation émettrice et droits de diffusion renseignés |
| `consent.required` | consentements | bloquant | Consentements valides pour personnes identifiables et savoirs communautaires |
| `consent.sacred` | consentements | bloquant, rejet | Aucun contenu `sacred` ou `restricted` |
| `consent.living_person_sheet` | consentements | bloquant | (phase 2) aucune fiche de personne vivante sans consentement |
| `sources.unsourced` | sources | information | Repère les blocs sans source pour « Non sourcé » |

- Chaque résultat conserve son issue, sa gravité, la version de la règle et ses preuves.
- Une issue `uncertain` peut être **levée** par une personne habilitée (`publication.authorize`), avec une raison écrite ; la décision est journalisée.
- **Journal** : `PUBLICATION_CHECKED`. **Erreurs** (côté demande) : `CONSENT_REQUIRED`, `SACRED_NOT_PUBLISHABLE`.

### 9.13 Générer la copie publique et publier (P8, R16)

- **Qui** : système (publisher), après une campagne `ready`.
- **Effets** :
  - **page entière** sans bloc sensible : réutilise le contenu du fichier archivé, **nettoyé de ses métadonnées cachées** ;
  - **publication partielle** : nouvelle page publique rendue à partir des seuls blocs autorisés, avec la mention « Extrait — blocs publiés », texte public limité à ces blocs ;
  - numéro public = numéro de la page archivée (citation stable) ; « Non sourcé » calculé ; empreinte de la copie publique enregistrée ;
  - la copie d'une page est **générée une seule fois** ; régénération seulement si une règle de nettoyage change de version.
- **Journal** : `PUBLICATION_PUBLISHED`. **Événement** : `PublicationPublished`. **Historique** : `PUBLISHED`.

Réalisation (E11.2b, ADR 0068) : le contenu de la copie est calculé par le domaine pur `publication/domain/public_copy.py` (`select_page_copy`, `select_publication_copies`, `public_identifier`) à partir de la résolution du périmètre. Un bloc `sacred` ou `restricted` qui y parvient fait refuser la page (seconde vérification INV-12) ; une page dont aucun bloc n'est gardé n'a pas de copie. La citation est traduite par le service d'E11.3.

Réalisation (E11.2c1, ADR 0069) : `publication/providers/public_copy_maker.py` produit, en mémoire, la copie nettoyée d'une page entière (PDF/A archivé reconstruit sans propriétés, XMP, pièces jointes ni actions), la miniature de la page, ainsi que la miniature et la version légère de chaque bloc image. Chaque fichier repasse `security.formats`, `hidden_metadata.strip` et son empreinte (`publication/domain/copy_files.py`) ; un résultat autre que `passed` refuse la copie de la page (INV-11). Le rendu partiel et les fichiers texte suivent en E11.2c2 ; aucune copie de page n'est produite pour un bloc audio.

Réalisation (E11.2c2, ADR 0070) : `PublicCopyMaker.partial_page` rend de nouveau la page avec ses seuls blocs gardés et la mention « Extrait — blocs publiés » (champ `excerpt` du gabarit d'archivage, jamais renseigné à l'archivage), puis la nettoie comme une page entière (`reused_archival_file` faux) ; `pdf_block` nettoie le PDF d'un bloc gardé, servi à part avec sa miniature ; `text_files` produit `public_text` (texte brut UTF-8) et `word_positions` (JSON trié et compact) à partir de la sélection d'E11.2b. Les règles de fichier sont rejouées sur les PDF et les images ; les fichiers texte ne sont contrôlés que par leur type et leur empreinte.

Réalisation (E11.3b, ADR 0072) : la publication est déclenchée par l'événement `PublicationReady`, émis aux deux passages à `ready`. Le publisher relit la demande verrouillée et sa dernière campagne (INV-11), résout de nouveau le périmètre (INV-3), lit et déchiffre les fichiers par la vérification de sceau d'`archiving`, produit la copie, puis écrit le bucket `public`, `pub` et enfin la zone privée (`publication`, `publication_page`, `public_representation`, `publication_history` `PUBLISHED`, `PUBLICATION_PUBLISHED`, `PublicationPublished`, `ready → published`). Le renvoi d'erratum n'est copié dans `pub` que si l'autre page est publiée dans la même publication (INV-9). Une seconde publication active du même document est refusée par `uq_publication_active_slug` (point ouvert).

### 9.14 Publier les pages futures (R15, H-03)

- **Déclencheur** : archivage d'une page d'un document dont une publication active couvre le document entier avec `include_future_pages = true`, et paramètre d'organisation `publication.auto_publish_future_pages` actif.
- **Effets** : campagne de contrôles **limitée à la nouvelle page** ; tout `passed` → la page est publiée **sans nouvelle validation humaine** ; sinon la page n'est pas publiée, la demande passe en `needs_correction` pour cette page, l'auteur est notifié, les pages déjà publiées ne changent pas.
- L'auteur peut désactiver l'inclusion à tout moment.
- **Journal** : `PUBLICATION_PAGE_ADDED`. **Historique** : `PAGE_ADDED`.

Réalisation (E11.7a, ADR 0079) : `publication.on_page_archived` (et `publication.on_publication_published`, qui rattrape les pages archivées avant la publication) lance, pour chaque publication `published` du document, une campagne limitée à la page (`publication_check_run.page_id`, acteur `system:future-pages`) si les conditions du domaine pur `publication/domain/future_pages.py` sont réunies (réglage `publication.auto_publish_future_pages` vrai ou absent, périmètre « document entier » sans élément page ou bloc, page archivée après le début de la campagne de la demande, ni exclue ni déjà publiée). Tout `passed` : événement `PublicationPageReady`, sans abonné jusqu'à E11.7b. Sinon : la page n'est pas publiée, la demande **reste `published`**, `publication_history` `CHECK_FAILED` et notification `publication_needs_correction` à `requested_by` (H-31). Une publication suspendue ne reçoit aucune page future. Le publisher écarte désormais de la publication d'une demande toute page archivée après le début de sa campagne (INV-11).

Réalisation (E11.7b, ADR 0080) : `publication.add_future_page` (file `publication`, `worker-publisher`) consomme `PublicationPageReady`. Sous le verrou d'organisation partagé (ADR 0073), la demande puis la publication verrouillées, il revérifie que la demande et la publication sont `published`, que H-03 est toujours active (`include_future_pages`, périmètre « document entier », `publication.auto_publish_future_pages`), que la campagne de l'événement est la plus récente de la page et que toutes ses règles bloquantes sont `passed` (INV-11), et que la page n'a jamais été dans la publication. Le périmètre de la demande est résolu de nouveau, seule la page est gardée (INV-3, INV-12). Il écrit le bucket `public`, puis `pub` (`add_page` : page, blocs, `search_entry`, `public_page_count` recompté, `updated_at` et `datestamp` OAI), puis `publication_page`, `public_representation`, l'historique `PAGE_ADDED` et le journal `PUBLICATION_PAGE_ADDED`. Les renvois d'erratum sont posés dans les deux sens, seulement entre pages publiées de la même publication (INV-9). La demande reste `published` ; aucune autre page ne change ; `publisher rebuild` refait le même état.

Réalisation (E11.7c, ADR 0081) : une page future bloquée attend une décision humaine, avec les droits d'`authorize` :

- **lever un doute** : résultat `uncertain` bloquant de la dernière campagne terminée de la page, par `POST /publication-check-results/{id}/override`. L'historique reçoit `CHECK_OVERRIDDEN` avec le membre, le journal `PUBLICATION_CHECK_OVERRIDDEN`. Si la campagne devient prête, `PublicationPageReady` part ;
- **relancer les contrôles de la page** : `POST /publication-requests/{id}/pages/{page_id}/recheck`, nouvelle campagne remplie par `publication.on_page_recheck_requested`, avec la même sortie qu'une page future.

La demande ne change jamais d'état. `GET /publication-requests/{id}` montre où en est chaque page future (`checking`, `blocked`, `ready`, `published`).

### 9.15 Retirer, laisser expirer, suspendre, reprendre une publication (R17)

| Action | Qui | Effet sur le portail | Journal |
|---|---|---|---|
| Retirer | `publication.withdraw` (auteur sur ses documents, archiviste, org_admin) | Plus accessible ; copie publique supprimée (H-23) ; moissonnage signale la suppression | `PUBLICATION_WITHDRAWN` |
| Expirer | système, à la date prévue | Identique au retrait | `PUBLICATION_EXPIRED` |
| Suspendre | `publication.suspend` (org_admin, platform_operator) | Plus accessible ; zone publique purgée, enregistrements privés conservés | `PUBLICATION_SUSPENDED` |
| Reprendre | mêmes rôles | De nouveau accessible | `PUBLICATION_RESUMED` 🔷 DOM-11 |

Dans tous les cas : **la page archivée n'est pas touchée**, l'historique et les empreintes sont conservés. `platform_operator` suspend **sans voir le contenu privé**.

Réalisation (E12.1a, ADR 0083) : le retrait et l'expiration déplacent l'état de la publication et de sa demande (`ended_at`), écrivent l'historique (`WITHDRAWN` avec le motif, ou `EXPIRED` sans acteur), le journal et `PublicationWithdrawn` ou `PublicationExpired` dans la même transaction. Le publisher supprime ensuite la copie publique (`pub`, bucket `public`, cache ; OAI-PMH `deleted`) et marque `deleted_at` sur les fichiers privés ; enregistrements et empreintes restent (H-23). `withdrawn` et `expired` sont terminaux : republier est une nouvelle demande. Pour la suspension (E12.1b), « copie conservée » désigne les enregistrements privés : la zone publique est purgée comme pour un retrait (ADR 0073), et la reprise refait la copie à l'identique.

Réalisation (E12.1b, ADR 0084) : la suspension et la reprise font passer ensemble la demande et la publication `published ⇄ suspended` (`ended_at` reste nul) ; historique `SUSPENDED` (motif dans `details.reason`) ou `RESUMED`, journal `PUBLICATION_SUSPENDED` (`reason_length` seulement) ou `PUBLICATION_RESUMED` (DOM-11), évènement `PublicationSuspended` ou `PublicationResumed`, dans la même transaction. Seul l'`org_admin` de l'organisation suspend ou reprend (`platform_operator` en E13). Le publisher purge la zone publique à la suspension sans marquer `deleted_at` ; à la reprise il refait la copie enregistrée à l'identique, sans recontrôle, et les pages archivées pendant la suspension sont rattrapées (H-03). Si la copie ne peut plus être refaite, la tâche échoue visiblement jusqu'à `kimoko publisher rebuild`.

Réalisation (E12.1c1, ADR 0085) : l'historique d'une publication se consulte par `GET /publications/{id}/history` (ordre chronologique, paginé par curseur, R17), réservé aux lecteurs du document (`document.read`) ; le motif d'un retrait ou d'une suspension n'est rendu qu'à ceux qui ont `publication.authorize` sur le document (la clé `details.reason` est retirée pour les autres).

Réalisation (E12.1c2, ADR 0085) : `PATCH /publications/{id}` modifie `expires_at` (futur ou `null`), `download_terms` et `include_future_pages` d'une publication `published` ou `suspended` (`publication.authorize` sur le document ; `PUBLICATION_INVALID_TRANSITION` sinon ; valeurs refusées en `VALIDATION_ERROR` : `NOT_IN_THE_FUTURE`, `EMPTY`, `INVALID`). Si rien ne change, aucune trace. Demande et publication changent ensemble ; historique `UPDATED`, journal `PUBLICATION_UPDATED` (noms des champs et nouvelle échéance, jamais de contenu) et évènement `PublicationUpdated` (`publication_id`, `request_id`, `document_id`, `future_pages_on`) dans la même transaction. Le publisher met à jour la seule ligne publique ; si `include_future_pages` passe à vrai, les pages futures sont rattrapées (H-03).

### 9.16 Signaler un contenu publié (H-12)

- **Qui** : tout visiteur, avec limitation de débit.
- **Effets** : signalement dans la file de l'**organisation émettrice** ; traitement par l'org_admin (résolution écrite) ; peut conduire à une suspension ou un retrait.
- **Historique** : `REPORTED`.

Réalisation du traitement (E12.2b, ADR 0086) : l'`org_admin` (`publication.report.handle`, second facteur) lit la file de son organisation, sans jamais voir le contact, puis traite chaque signalement **une fois** : résolution écrite (10 à 1000 caractères), action `none`, `suspend` ou `withdraw`. Dans une transaction, le signalement est fermé, le contact effacé (SEC-16), le journal `PUBLICATION_REPORT_HANDLED` écrit sans texte, et la publication suspendue ou retirée par le même chemin qu'au §9.15, la résolution servant de motif (historique `SUSPENDED` ou `WITHDRAWN`). Si la publication ne peut pas changer d'état, rien n'est écrit et le signalement reste ouvert.

Réalisation (E12.2a, ADR 0086) : le portail obtient un jeton anti-robot (`GET /public/v1/reports/challenge`), le visiteur envoie son signalement (`POST /public/v1/reports`, réponse toujours `202`) ; seul un signalement sur ce que le portail montre est écrit dans `pub.incoming_report`. Toutes les 5 minutes, le publisher le range dans `publication_report` de l'organisation émettrice (contact chiffré, message tel qu'écrit), écrit l'historique `REPORTED` et le journal `PUBLICATION_REPORTED` (sans message ni contact), avertit chaque `org_admin` (notification `publication_reported`), puis supprime la ligne publique. Le traitement (résolution, suspension, retrait, effacement du contact) vient en E12.2b.

### 9.17 Retirer exceptionnellement une page archivée (H-02)

- **Demande** : `page.withdraw.request` (auteur sur ses documents, archiviste, org_admin) avec motif, justification et mention publique.
- **Approbation** : `page.withdraw.approve` — **deux** approbations distinctes, une par un `org_admin`, une par un `archivist`, différentes du demandeur quand c'est possible.
- **Exécution** (après la seconde approbation) : page `withdrawn` ; quarantaine ; mention publique à la place de la page ; retrait de toute publication de la page (remplacée par la mention) ; retrait de l'index ; si demandé et justifié par une obligation légale, **effacement cryptographique**. Réalisation (E12.4b2, ADR 0090) : `publication.on_page_withdrawn` remplace la page publique par la mention au même numéro (sans titre, bloc, fichier ni entrée de recherche ; la mention n'est comptée ni dans `public_page_count` ni dans les renvois d'erratum) ; une publication suspendue la reçoit à sa reprise ; une publication vidée est retirée par le système (`system:page-withdrawal`). Décision C : une source qui désigne une page retirée ne compte plus, et un bloc qui n'a plus d'autre source s'affiche « Non sourcé » (INV-8), sans écriture privée.
- **Journal** : `PAGE_WITHDRAWAL_REQUESTED`, `PAGE_WITHDRAWAL_APPROVED` (×2), `PAGE_WITHDRAWN`, `PAGE_CRYPTO_SHREDDED`. **Événement** : `PageWithdrawn`.

### 9.18 Gérer sources et consentements

| Action | Qui | Règles | Journal |
|---|---|---|---|
| Créer une source, la lier à un bloc | auteur, invités (sur un brouillon) | Bloc `draft` uniquement | `PAGE_DRAFT_UPDATED` |
| Confirmer un type de source | `source.type.confirm` (archiviste) | Possible après archivage | `SOURCE_TYPE_CONFIRMED` |
| Enregistrer un consentement | `consent.manage` (auteur sur ses documents, archiviste, org_admin) | Preuve obligatoire pour `community_fpic` | `CONSENT_RECORDED` |
| Supprimer un brouillon qui en porte | qui peut supprimer le brouillon | Les consentements disparaissent avec lui (ADR 0026) | `CONSENT_DELETED_DRAFT` |
| Révoquer un consentement | mêmes rôles | Retrait automatique des pages concernées de leurs publications (E12.3, ADR 0087) | `CONSENT_REVOKED` + `ConsentRevoked` ; puis `PUBLICATION_PAGE_REMOVED` (et `PUBLICATION_WITHDRAWN` si plus aucune page) |

### 9.19 Changer un statut ou un niveau de validation (R19, H-01)

- **Qui** : selon `validation_transition_rule` (§6.6) ; statut : auteur sur ses documents, archiviste.
- **Préconditions** : transition autorisée ; raison écrite ; acteur humain ; `documented_fact` sur un contenu `ai`/`human_ai` exige une source vers une page archivée.
- **Effets** : nouvelle valeur ; trace dans `status_change`.
- **Journal** : `STATUS_CHANGED`. **Erreurs** : `VALIDATION_TRANSITION_FORBIDDEN`, `AI_CANNOT_VALIDATE`.

### 9.20 Gérer son organisation (P12)

- **Qui** : `org.members.manage` (org_admin).
- **Effets** : inviter (création du compte d'identité et message d'invitation), attribuer et retirer des rôles, inviter un contributeur sur un document (`document.invite` : auteur sur ses documents, org_admin), révoquer une adhésion. Consulter le journal (`audit.read`) et le registre des traitements.
- **Journal** : `USER_INVITED`, `ROLE_GRANTED`, `ROLE_REVOKED`.

### 9.21 Rechercher (P9, P10)

- **Privé** : uniquement ce que l'utilisateur a le droit de lire (§10) — ses documents (y compris ses brouillons), les pages archivées de son organisation selon la visibilité interne ; résultats = document, numéro de page, extrait, contexte, ouverture sur la page au bon passage ; recherche aussi dans les scans (OCR) et les audios (transcription).
- **Public** : uniquement les pages publiées ; aucun contenu non publié, même dans un compteur.

### 9.22 Collecter hors connexion (P11)

Création de documents, pages et blocs (photos, textes, audios) **en construction** sur l'appareil, synchronisés au retour du réseau sans doublon. En cas de conflit, la version du serveur l'emporte et la version locale est conservée comme **copie de brouillon**. **Aucune action irréversible** (archiver, sceller, publier, retirer) hors connexion. L'original d'une photo est toujours envoyé (H-24).

---

## 10. Règles de visibilité

Règles métier de lecture ; leur mise en œuvre (politiques, RLS, filtres) est dans `SECURITY_MODEL.md`. Elles s'appliquent **à tout** : affichage, recherche, compteurs, suggestions, exports, envois à l'IA (R21).

| Objet | Qui le voit |
|---|---|
| Page en construction | Son auteur et les contributeurs invités du document (R1). Jamais un autre membre, même archiviste ou administrateur 🔷 DOM-12. |
| Page archivée d'un document `internal_visibility = org` | Tous les membres de l'organisation ayant `document.read` (H-21). |
| Page archivée d'un document `restricted` | Auteur, invités, archivistes. |
| Page retirée (contenu) | Les deux approbateurs seulement (quarantaine). La **mention** de retrait est visible de ceux qui voyaient la page. |
| Original importé, fichiers privés | Ceux qui voient la page ; chaque accès à un original est journalisé. |
| Contenu publié | Tout le monde, via le portail uniquement. |
| Journal | Auteur : journal de ses documents ; archiviste et org_admin : toute l'organisation ; supervision centrale : anomalies agrégées **sans contenu** ; exploitant : journal technique. |
| Contenu d'une autre organisation | Personne (réponse « introuvable »). |

Principes :
- **L'existence** d'une ressource inaccessible n'est jamais révélée (pas de différence entre « inexistant » et « interdit »).
- Aucun **compteur** ni **agrégat** n'inclut de contenu que le lecteur ne pourrait pas lire.
- Le **droit de publier** n'implique pas le droit de lire tout le fonds, et inversement.

---

## 11. Événements de domaine

Un événement est un fait accompli, nommé au passé, immuable, versionné. Sa charge utile ne contient **que des identifiants et des métadonnées** (jamais de contenu documentaire, jamais de donnée personnelle). Champs communs à tous : `event_id`, `event_type`, `version`, `occurred_at`, `organization_id`, `actor_id` (ou acteur système), `correlation_id`.

| Événement | Émis quand | Champs spécifiques | Consommateurs (cf. `ARCHITECTURE.md` §11) |
|---|---|---|---|
| `UploadCompleted` | Un téléversement est terminé | `file_id`, `purpose` | Traitements (vérification) |
| `ImportUploaded` | Le fichier d'un import est vérifié sain et l'import passe `converting` (E7.3, même transaction) | `imported_file_id`, `document_id`, `original_file_id`, `original_format` | Traitements (conversion) |
| `ImportConverted` | La conversion d'un import a réussi (E7.2c, ADR 0049) | `imported_file_id`, `page_count`, `conversion_engine`, `rendition_file_id`, `page_rendition_file_ids`, `page_preview_file_ids` | Archivage (revue) |
| `ImportConversionFailed` | La conversion d'un import a échoué (E7.2c) | `imported_file_id`, `error_code` | Archivage (état `failed`) |
| `PageArchived` | Une page est scellée | `page_id`, `document_id`, `number`, `sealed_hash`, `is_erratum` | Traitements, Documents, Publication ; Connaissances, Veille (ph. 2–3) |
| `PageTextUpdated` | Une nouvelle version courante du texte reconnu existe | `page_id`, `block_id`, `engine`, `engine_version` | Recherche |
| `PageRecognitionRequested` | Une commande demande de refaire le texte reconnu d'une page archivée (E6.4) | `page_id` | Traitements (`ingestion.rerun_ocr`) |
| `DocumentSealed` | Un document est scellé | `document_id` | Publication |
| `PageWithdrawn` | Un retrait exceptionnel est exécuté (E12.4b, ADR 0089) | `page_id`, `document_id`, `withdrawal_id`, `reason_code`, `crypto_shred` | Publication, Stockage, Archivage (révocation des exports prêts, E13.4b2) (la recherche privée ne lit que les pages `archived`) |
| `PageCryptoShredded` | La clé d'une page retirée est effacée (E12.4c, ADR 0091) | `page_id`, `withdrawal_id` | Ingestion (supprime texte reconnu et dérivés, décision A ; vide le texte saisi des blocs, option 2) |
| `ConsentRevoked` | Un consentement est révoqué | `consent_id`, `page_id?`, `block_id?` | Publication |
| `PublicationRequestSubmitted` | Une demande est envoyée à l'autorisation (E10.2a) | `request_id`, `document_id` | — |
| `PublicationRequestCancelled` | Une demande est abandonnée avant autorisation (E10.2a) | `request_id`, `document_id` | — |
| `PublicationAuthorized` | Une demande est autorisée | `request_id`, `document_id` | Publication (contrôles) |
| `PublicationReady` | Toutes les règles bloquantes de la campagne sont `passed` : la demande passe à `ready` (fin de campagne ou levée d'un doute, E11.3b1) | `request_id`, `document_id`, `run_id` | Publication (publisher) |
| `PublicationPageReady` | Une page future a passé toutes les règles bloquantes de sa campagne (E11.7a, ADR 0079) | `request_id`, `publication_id`, `document_id`, `page_id`, `run_id` | Publication (publisher, E11.7b) |
| `PublicationPublished` | Une publication est en ligne : la demande passe à `published` (E11.3b3) ; les pages futures (H-03) sont à venir | `publication_id`, `request_id`, `document_id` | Veille (ph. 3) |
| `PublicationWithdrawn` | Une publication est retirée | `publication_id`, `request_id`, `document_id` (E12.1a) | Publication (publisher) |
| `PublicationExpired` | Une publication a expiré | `publication_id`, `request_id`, `document_id` (E12.1a) | Publication (publisher) |
| `PublicationSuspended` / `PublicationResumed` | Modération | `publication_id` | Publication (publisher) |
| `PublicationUpdated` | Modification des options (E12.1c2, ADR 0085) | `publication_id`, `request_id`, `document_id`, `future_pages_on` | Publication (publisher) |
| `FixityFailed` | Une vérification d'intégrité échoue | `file_object_id`, `copy_location` | Administration |
| `ExportRequested` | L'auteur ou l'archiviste demande l'export autonome d'un document | `export_id`, `document_id`, `second_factor` | Archivage |
| `SealVerificationRequested` | Un lecteur demande la vérification du sceau d'une page | `page_id` | Archivage |

Un nouvel événement est ajouté ici **et** dans `ARCHITECTURE.md` §11, dans la même PR.

---

## 12. Opérations journalisées

Toute opération métier est inscrite au journal dans la **même transaction** que l'opération (R20). Catalogue de la phase 1 (codes stables, en anglais) :

| Domaine | Opérations |
|---|---|
| Identité | `USER_INVITED`, `USER_PROVISIONED`, `USER_PROFILE_UPDATED`, `ROLE_GRANTED`, `ROLE_REVOKED`, `MEMBERSHIP_REVOKED`, `INVITATION_ACCEPTED`, `GUEST_INVITED`, `GUEST_REVOKED` |
| Documents | `DOCUMENT_CREATED`, `DOCUMENT_UPDATED`, `DOCUMENT_SEALED` |
| Pages | `PAGE_CREATED`, `PAGE_DRAFT_UPDATED`, `PAGE_REORDERED`, `PAGE_DELETED_DRAFT`, `PAGE_ARCHIVED`, `PAGE_ERRATUM_ADDED`, `PAGE_TEXT_RECORDED`, `PAGE_DERIVATIVE_RECORDED`, `PAGE_RECOGNITION_REQUESTED` |
| Retrait de page | `PAGE_WITHDRAWAL_REQUESTED`, `PAGE_WITHDRAWAL_APPROVED`, `PAGE_WITHDRAWAL_CANCELLED`, `PAGE_WITHDRAWN`, `PAGE_CRYPTO_SHREDDED`, `PAGE_DERIVATIVES_ERASED` (texte reconnu et dérivés d'une page à clé effacée supprimés, texte saisi des blocs vidé, E12.4c), `PAGE_QUARANTINE_READ` (lecture d'une page retirée par l'un de ses deux approbateurs, E12.4b3) |
| Import | `IMPORT_UPLOADED`, `IMPORT_CONVERTED`, `IMPORT_CONVERSION_FAILED`, `IMPORT_PAGE_EDITED`, `IMPORT_PAGE_REVIEWED`, `IMPORT_ACCEPTED`, `IMPORT_ACCEPT_FAILED`, `IMPORT_REJECTED` |
| Provenance | `SOURCE_CREATED`, `SOURCE_TYPE_CONFIRMED`, `STATUS_CHANGED`, `CONSENT_RECORDED`, `CONSENT_REVOKED`, `CONSENT_DELETED_DRAFT` |
| Publication | `PUBLICATION_REQUESTED`, `PUBLICATION_SUBMITTED`, `PUBLICATION_CANCELLED`, `PUBLICATION_AUTHORIZED`, `PUBLICATION_CHECKED`, `PUBLICATION_CHECK_OVERRIDDEN`, `PUBLICATION_PUBLISHED`, `PUBLICATION_PAGE_ADDED`, `PUBLICATION_PAGE_REMOVED`, `PUBLICATION_SUSPENDED`, `PUBLICATION_RESUMED`, `PUBLICATION_UPDATED`, `PUBLICATION_WITHDRAWN`, `PUBLICATION_EXPIRED`, `PUBLICATION_REPORTED`, `PUBLICATION_REPORT_HANDLED`, `PUBLIC_ZONE_REBUILT` |
| Accès et intégrité | `FILE_ACCESSED`, `FIXITY_CHECKED`, `FIXITY_FAILED`, `ORPHAN_PURGED`, `WORKING_FILE_PURGED`, `EXPORT_CREATED`, `EXPORT_FAILED`, `EXPORT_EXPIRED`, `EXPORT_REVOKED`, `AUDIT_CHAIN_VERIFIED` |
| Organisations | `ORGANIZATION_CREATED` (organisation canari, acteur `system:canary`, E11.8, ADR 0082) |
| Paramètres | `ORG_SETTINGS_UPDATED`, `POLICY_UPDATED`, `PROCESSING_REGISTER_UPDATED` |
| IA (phase 2) | `AI_CALL` (modèle, version, identifiants des passages envoyés) |

🔷 **DOM-13** — Les codes `USER_PROVISIONED`, `USER_PROFILE_UPDATED` (E1.5b), `MEMBERSHIP_REVOKED`, `GUEST_INVITED`, `GUEST_REVOKED`, `PAGE_REORDERED`, `PUBLICATION_CHECK_OVERRIDDEN`, `PUBLICATION_RESUMED`, `PUBLICATION_UPDATED`, `PUBLICATION_REPORTED` (E12.2a, ADR 0086), `PUBLICATION_REPORT_HANDLED`, `AUDIT_CHAIN_VERIFIED`, `ORG_SETTINGS_UPDATED`, `POLICY_UPDATED`, `PROCESSING_REGISTER_UPDATED` complètent l'extrait du dossier technique (§6.8), qui était annoncé « à compléter ».

`PUBLIC_ZONE_REBUILT` (E11.3c, ADR 0073) : écrite par `kimoko publisher rebuild`, objet `organization`, acteur système `system:publisher`, `details` = compteurs seulement (`rebuilt`, `withdrawn`, `refused`, `deleted_objects`). Aucune ligne `publication_history`.

Le champ `details` d'une entrée contient des identifiants, des codes et des valeurs d'état ; **jamais** de titre, de texte de bloc, de nom de personne concernée ni de contenu de fichier.

Opérations d'identité (E2.1c) : `USER_PROVISIONED` et `USER_PROFILE_UPDATED` (noms des champs modifiés, jamais leurs valeurs) s'inscrivent dans la chaîne de l'**organisation principale**, dont tout membre de Kimoko est visiteur (le périmètre personnel H-25 n'a pas de chaîne) ; `ROLE_GRANTED` et `ROLE_REVOKED` donnent **une entrée par rôle**, sur l'adhésion (`membership`), ou sur le membre (`app_user`) dans la chaîne `platform` pour un rôle de plateforme ; `MEMBERSHIP_REVOKED` porte les rôles retirés ; `USER_INVITED` et `INVITATION_ACCEPTED` portent sur l'invitation, avec les codes de rôle, jamais l'adresse. `kimoko bootstrap` agit comme acteur système `system:bootstrap`, en deux transactions (organisation, puis plateforme, DB-04).

---

## 13. Codes d'erreur métier

Codes stables renvoyés dans `problem+json` (`code`). Le message affiché est en français, via i18n.

| Code | Situation |
|---|---|
| `NOT_FOUND` | Ressource inexistante **ou** inaccessible (jamais de distinction) |
| `PAGE_SEALED` | Tentative de modifier une page archivée ou retirée |
| `DOCUMENT_SEALED` | Tentative d'ajouter ou modifier dans un document scellé |
| `ARCHIVE_PRECHECK_FAILED` | Contrôles préalables à l'archivage en échec (liste jointe) |
| `ARCHIVE_TOKEN_INVALID` | Jeton d'archivage invalide ou expiré |
| `ARCHIVE_TOKEN_STALE` | Le brouillon a changé depuis l'aperçu |
| `DRAFT_PAGES_REMAIN` | Scellement impossible : pages en construction (liste jointe) |
| `NO_ARCHIVED_PAGE` 🔷 DOM-06 | Scellement impossible : aucune page archivée |
| `ERRATUM_TARGET_INVALID` 🔷 DOM-03 | La page à corriger n'est pas une page archivée du même document |
| `SCOPE_NOT_ARCHIVED` | Périmètre de publication contenant du non-archivé |
| `PUBLICATION_INVALID_TRANSITION` | Transition de publication interdite |
| `CONSENT_REQUIRED` | Consentement manquant ou invalide |
| `SACRED_NOT_PUBLISHABLE` | Contenu sacré ou réservé dans un périmètre de publication |
| `VALIDATION_TRANSITION_FORBIDDEN` | Transition de validation non autorisée pour ce rôle |
| `AI_CANNOT_VALIDATE` | Tentative de validation par l'IA |
| `WITHDRAWAL_APPROVAL_INVALID` 🔷 DOM-14 | Approbation de retrait par un rôle non habilité ou par la même personne deux fois |
| `QUOTA_EXCEEDED` | Quota dépassé (IA, phase 2) |
| `UPLOAD_HASH_MISMATCH` | Empreinte calculée ≠ empreinte annoncée |
| `UNSUPPORTED_MEDIA_TYPE` | Type de fichier non autorisé (type réel) |
| `OFFLINE_IRREVERSIBLE_FORBIDDEN` 🔷 DOM-15 | Action irréversible reçue par la synchronisation hors connexion |

Cette liste ne reprend que les codes métier principaux. Le catalogue complet, qui fait foi (codes d'authentification comme `MFA_REQUIRED`, de validation d'entrée, de concurrence, d'idempotence, de téléversement, d'import et de retrait), est dans `API_SPECIFICATION.md`. Un nouveau code s'ajoute d'abord dans ce catalogue.

---

## 14. Paramètres d'organisation (politiques métier)

Les choix susceptibles de varier selon l'organisation sont des **paramètres**, pas du code. Valeurs par défaut :

| Paramètre | Défaut | Effet |
|---|---|---|
| `publication.auto_publish_future_pages` | `true` | Active la publication automatique des pages futures (H-03) |
| `publication.default_license` | `CC-BY-NC-4.0` | Licence proposée à la demande |
| `publication.declaration_version` | `2026-11` | Version de la déclaration de responsabilité à accepter |
| `archiving.require_source_or_unsourced` | `true` | Contrôle R5 sur les sources (ne peut pas être désactivé pour une publication publique) |
| `archiving.allow_bulk_archive` | `true` | Archivage groupé (H-07) |
| `ocr.languages` | `["fra", "eng"]` | Langues d'OCR |
| `ocr.engine` | `tesseract` | Moteur d'OCR |
| `ai.enabled` | `false` | Couche IA (phase 2) |
| `ai.provider` | `local` | Fournisseur IA |
| `ai.allow_remote_provider` | `false` | Autorise l'envoi à un fournisseur distant |
| `ai.monthly_quota_tokens` | `0` | Quota IA |
| `export.ttl_days` | `7` | Durée de vie d'un export prêt, de 1 à 30 jours (ADR 0093) |
| `export.max_bytes` | `5368709120` | Taille maximale des fichiers d'un export, en clair ; 5 Gio au plus (ADR 0093) |
| `export.request_timeout_hours` | `24` | Délai après lequel une demande d'export jamais construite passe à `failed`, de 1 à 168 heures (🟡 hypothèse, ADR 0093 point 13) |
| `invitation.ttl_days` | `14` | Durée de validité d'une invitation, de 1 à 90 jours (🟡 H-28, ADR 0016) |
| `notifications.email.<type>` | défaut du catalogue (`NotificationKind.email`) | Envoie aussi par e-mail les notifications de ce type (booléen ; toute autre valeur est ignorée) (🟡 H-31, ADR 0020) |
| `immersion.visitor_mode` | `true` | Immersion des visiteurs sur le contenu publié (H-05, phase 2) |

Toute modification est journalisée (`ORG_SETTINGS_UPDATED`). Un paramètre ne peut **jamais** affaiblir un invariant (ex. aucun paramètre ne rend publiable un contenu `sacred` ni ne fait d'un `uncertain` un succès).

---

## 15. Domaine des phases 2 à 4 (réservé)

**Ne pas implémenter avant instruction.** Les noms ci-dessous sont **réservés** et les règles **déjà décidées** ; elles conditionnent des choix de la phase 1 (frontières, colonnes de confiance, événement `PageArchived`).

### 15.1 Recherche relationnelle et patrimoine de connaissances (phase 2)

| Concept | Identifiant | Règles clés |
|---|---|---|
| Passage | `passage` | Unité de la recherche relationnelle ; découpé **uniquement** dans des pages archivées, une seule fois ; référence page, bloc, positions ; aucun document n'est copié. |
| Vecteur | `passage_embedding` | Recherche par le sens. |
| Entité | `entity` | Personne, lieu, événement, institution, période, concept, théorie, découverte, famille, objet ; extraite à l'archivage ; statut, origine, validation. |
| Mention | `entity_mention` | Lien entité ↔ passage ; proposée par l'IA, validée par une personne. |
| Relation entre entités | `entity_relation`, `relation_evidence` | Toujours justifiée par des passages. |
| Relation entre passages | `passage_relation` | 12 types en 4 familles : **accord** (similitude, complémentarité, explication), **désaccord** (opposition, nuance, exception), **logique** (causalité, généralisation, application), **cadre** (contexte, chronologie, définition). Deux passages ou plus ; **justification obligatoire** ; reste `proposed` tant qu'une personne ne l'a pas validée. |
| Fiche | vue `entity_sheet` | Page de synthèse d'une entité. **Visibilité stricte** ✅ : visible seulement si au moins une de ses sources est accessible au lecteur ; n'affiche que ce que ces sources établissent ; ni compteur global ni lien fondé sur un document privé ; sur le portail, uniquement des pages publiées. |
| Fiche de personne vivante | `entity.is_living_person` | **Privée par défaut** ✅ ; consentement pour toute publication. |
| Annotation de source | `source_annotation` | Ajout daté et attribué d'une source à un bloc archivé, sans altérer la page (H-22). |
| Contestation | — | Tout lecteur authentifié peut contester avec une source → `contested`. |
| Validation par les pairs | `knowledge_validation` | 1 à 2 validations indépendantes ; validateur ≠ auteur. |

### 15.2 Couche IA (phase 2)

- **Une seule couche IA**, remplaçable ✅ ; elle n'accepte que des **passages autorisés** pour le demandeur.
- Toute sortie : `origin='ai'`, `validation_level='proposed'` ; chaque affirmation porte ses citations ; sans citation valide → « Non sourcé » ; référence inventée → supprimée et signalée.
- Traçabilité : modèle, version, gabarit de prompt, identifiants des passages (`ai_trace`).
- Les données ne servent jamais à l'entraînement ; modèles locaux par défaut ; fournisseur distant seulement si l'organisation l'autorise.

### 15.3 Immersion (phase 2 individuelle, phase 3 collaborative)

- Cinq capacités : **explorer, rapprocher, confronter, dialoguer, produire**.
- Seul le contenu **archivé** entre dans une immersion ; un visiteur ne voit que le **publié** (H-05) ; un membre voit l'archivé auquel il a droit.
- Les droits s'appliquent aux extraits, synthèses, réponses de l'IA et livrables ; une immersion ne donne jamais accès à un document privé parce qu'un autre participant en a extrait un passage.
- **Jamais d'opposition fabriquée** : si aucune source contraire n'existe, le système le dit.
- Moteur de pluralité : orientation (neutre, thèse, antithèse, synthèse, critique, alternative), ouverture du champ (strict, élargi, interdisciplinaire, libre), types de sources, contexte, profondeur.
- Dialogue : sept catégories de questions (compréhension, précision, confrontation, ouverture, raisonnement, créativité, vérification) ; les réponses de l'utilisateur sont des **contributions** au niveau `proposed`, pas des faits.
- Livrables : jamais automatiques ; action explicite « Enregistrer comme document » → document **en construction**, archivable puis publiable (H-13).
- Rôles collaboratifs : initiateur, participant, chercheur, encadreur, validateur, observateur. Votes = priorisation uniquement ✅.
- Historique complet ; pause et reprise.

### 15.4 Laboratoire d'idées (phase 3, manuel possible dès la phase 2)

- Une idée est un **objet indépendant** de la conversation, **privée par défaut**, partageable (moi, équipe, communauté).
- Cycle : idée (`emerging_idea`) → hypothèse (énoncé testable + ce qui la réfuterait, obligatoire) → recherche documentaire → confrontation → expérimentation → résultat (`experimental_result`, même négatif) → nouvelle connaissance (`documented_fact` **après validation**).
- États de vie conservés : `on_hold` (en veille), `abandoned`, `refuted` — une piste écartée a une valeur scientifique.
- Mode confidentiel avant brevet : exclu de toute recherche autre que celle de son auteur et de l'IA distante.

### 15.5 Transmission, veille, découverte, décision (phases 3–4)

| Domaine | Règles décidées |
|---|---|
| Transmission (`transmission`) | Ressources = documents de la plateforme ; chaque question renvoie à ses pages ; uniquement sur du contenu publié ou autorisé à l'usage pédagogique (`educational_use`) ; rien de non sourcé. |
| Veille (`watch`) | Corpus ✅ : organisation, portail public, sources externes via connecteurs (métadonnées et liens seulement, licence déclarée obligatoire, H-04) ; alerte uniquement sur du contenu visible par l'utilisateur, jamais sur un brouillon, déclenchée à l'archivage ou à la publication ; une alerte « contradiction » renvoie aux deux passages. |
| Découverte de l'inconnu (`discovery`) | Sujets très documentés mais peu reliés, contradictions inexpliquées, rapprochements utiles, informations manquantes, hypothèses nouvelles ; sorties au statut `emerging_idea`, 3 à 5 pistes classées, notées par l'utilisateur. |
| Décision (`decision`) | Scénarios avec sources, hypothèses et trous documentaires obligatoires ; aucun scénario sans source ; pas de recommandation par défaut ; l'humain décide. |

---

## 16. Précisions DOM-xx et questions encore ouvertes

### 16.1 Précisions apportées par ce document

Elles sont implémentées telles quelles mais **isolées**, et reportées dans un ADR (`docs/adr/`) au moment de l'epic concerné. Gael peut en trancher autrement.

| ID | Précision | Pourquoi | Isolée dans |
|---|---|---|---|
| DOM-01 | Le slug d'un document ne change plus après la première page archivée | La citation stable (R6, H-18) l'utilise | Règle du service `documents` |
| DOM-02 | Un document ne peut être la suite que d'un document de la même organisation, et la chaîne des suites ne boucle jamais (E8.4 : ni auto-référence, ni boucle de deux maillons ou plus) | Isolation (R21) ; une chaîne est une ligne | Règle du service `documents` + trigger `trg_document_continuation_org` |
| DOM-03 | Un erratum corrige une page archivée du même document | Le renvoi est affiché dans le document (R3) | Règle du service de pages de `documents` (E8.2 : l'erratum est un brouillon de page) + trigger `trg_page_erratum_target` |
| DOM-04 | Sur un fonds institutionnel, archivistes et administrateurs peuvent aussi créer des pages | Ils peuvent y archiver et sceller (matrice des droits) | `documents.policies` |
| DOM-05 | Un contributeur invité peut supprimer un brouillon du document où il est invité | Il peut écrire les brouillons (H-08) | `documents.policies` |
| DOM-06 | On ne scelle pas un document sans aucune page archivée | La machine à états ne prévoit `sealed` que depuis `archived` | Règle du service `archiving` |
| DOM-07 | Une demande en `needs_correction` peut être abandonnée (`cancelled`) | Éviter des demandes bloquées indéfiniment | Machine à états de `publication` |
| DOM-08 | Valeurs initiales des transitions de validation (§6.6) | H-01 ne fixait pas les rôles | Données `validation_transition_rule` |
| DOM-09 | **Après le scellement d'un document, aucun erratum n'est possible** ; la confirmation de scellement le dit explicitement | INV-10 interdit tout ajout de page ; R3 corrige « en fin de document ». En phase 2, l'annotation de source (H-22) et la contestation permettent de signaler une erreur sans ajouter de page | Message de confirmation + règle du service |
| DOM-10 | Valeurs par défaut des contrôles R5 pour les pages importées (§9.10) | R5 s'applique à toute page archivée, R12 rend les pages importées archivées | Service `ImportService` |
| DOM-11 | La reprise après suspension est journalisée (`PUBLICATION_RESUMED`) | R17 | Catalogue des opérations |
| DOM-12 | Un archiviste ou un administrateur ne voit **pas** les brouillons d'un auteur (sauf sur un fonds institutionnel où il est auteur ou invité) | R1 : « uniquement par son auteur et ses contributeurs invités » | `documents.policies` |
| DOM-13 | Compléments du catalogue des opérations journalisées (§12) | Le dossier l'annonçait « à compléter » | Catalogue |
| DOM-14 | Code d'erreur dédié aux approbations de retrait invalides | Rendre la double validation explicite | `core.errors` |
| DOM-15 | Code d'erreur dédié aux actions irréversibles reçues hors connexion | §5.1 du dossier : aucune action irréversible hors connexion | `core.errors` |

**À trancher en priorité** : DOM-09 (erratum impossible après scellement) et DOM-12 (archivistes sans accès aux brouillons), qui touchent directement l'usage.

### 16.2 Questions métier encore ouvertes (non bloquantes pour la phase 1)

Reprises du document global §7.2, sans effet sur le code de la phase 1 :

- Pays et partenaire du pilote.
- Modèle économique (abonnement par organisation, par utilisateur, licence).
- Liste précise des sources externes de la veille et de leurs droits d'usage (avant la phase 3, H-04).

Toute nouvelle question rencontrée pendant l'implémentation suit `CLAUDE.md` §4 : option la plus prudente, isolée, ADR, signalement.
