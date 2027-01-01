# API_SPECIFICATION.md — Spécification des API de Kimoko

> **Pack Claude Code**, fichier 5/8 · **Version** 1.0 — 30/11/2026 · **Emplacement** : `docs/API_SPECIFICATION.md`
> **Dérivé de** : `docs/dossier-technique.md` (§7) ; aligné sur `ARCHITECTURE.md`, `DOMAIN_MODEL.md` (cas d'usage §9, codes d'erreur §13) et `DATABASE_DESIGN.md`.
> **Lire avant de** : ajouter ou modifier un endpoint, un schéma Pydantic de requête ou de réponse, un code d'erreur, le client TypeScript, ou une page du portail qui consomme l'API publique.

Ce document est la **référence des contrats HTTP**. Le contrat exécutable est le fichier OpenAPI généré par FastAPI et versionné dans `contracts/` ; ce document en fixe les principes, le catalogue et les contrats des actions critiques. **En cas d'écart entre ce document et `contracts/*.json`, c'est un défaut** : on corrige l'un ou l'autre dans la même PR.

**Marqueurs** : ✅ décision de Gael · 🟡 H-xx hypothèse du dossier technique · 🔷 ARCH-xx / DOM-xx / DB-xx précisions des fichiers précédents · 🔷 **API-xx** précision apportée par ce document (à reporter dans un ADR au moment de l'epic concerné).

---

## Sommaire

1. [Les trois API](#1-les-trois-api)
2. [Principes communs](#2-principes-communs)
3. [Authentification et contexte d'organisation](#3-authentification-et-contexte-dorganisation)
4. [Erreurs](#4-erreurs)
5. [Idempotence et concurrence](#5-idempotence-et-concurrence)
6. [Pagination, filtres, tri](#6-pagination-filtres-tri)
7. [Objets communs](#7-objets-communs)
8. [API privée — catalogue](#8-api-privée--catalogue)
9. [API privée — contrats détaillés des actions critiques](#9-api-privée--contrats-détaillés-des-actions-critiques)
10. [API publique `/public/v1`](#10-api-publique-publicv1)
11. [OAI-PMH `/oai`](#11-oai-pmh-oai)
12. [Santé et exploitation](#12-santé-et-exploitation)
13. [Table des codes d'erreur](#13-table-des-codes-derreur)
14. [Endpoints réservés des phases 2 à 4](#14-endpoints-réservés-des-phases-2-à-4)
15. [Contrat OpenAPI, clients générés et tests](#15-contrat-openapi-clients-générés-et-tests)
16. [Précisions API-xx](#16-précisions-api-xx)

---

## 1. Les trois API

| API | Préfixe | Service | Authentification | Écriture | Consommateurs |
|---|---|---|---|---|---|
| **Privée** | `/api/v1` | `api` (zone privée) | Bearer JWT (Keycloak) + `X-Organization-Id` | Oui | PWA `apps/web` (client généré `packages/api-private`) |
| **Publique** | `/public/v1` | `public-api` (zone publique, lecture seule) | Aucune | Signalement uniquement (ARCH-07) | Portail `apps/portal` (client `packages/api-public`), tiers |
| **Moissonnage** | `/oai` | `public-api` | Aucune | Non | Moissonneurs OAI-PMH 2.0 |

Règles structurantes :
- L'API publique ne lit **que** `kimoko_public` et le bucket `public` ; elle n'expose jamais un identifiant interne de page privée (INV-3).
- Le portail n'appelle **que** l'API publique.
- Aucun endpoint de l'API privée n'est appelé par le portail, même pour un visiteur connecté en phase 1.

---

## 2. Principes communs

| Sujet | Règle |
|---|---|
| Style | REST + JSON, OpenAPI **3.1** généré par FastAPI |
| Versionnement | Dans le chemin (`/v1`). Changement incompatible → `/v2` en parallèle ; ajout de champ optionnel ou d'endpoint = compatible |
| Encodage | `application/json; charset=utf-8` ; erreurs `application/problem+json` |
| Nommage des champs | `snake_case` anglais ; identiques aux noms du domaine (`DOMAIN_MODEL.md` §2) |
| Identifiants | UUIDv7 en chaîne ; jamais d'identifiant séquentiel exposé ; l'API publique utilise des slugs et numéros de page |
| Dates | ISO 8601 UTC avec `Z` (`2026-11-23T10:14:03.512345Z`) ; dates métier `YYYY-MM-DD` ; affichage dans le fuseau de l'utilisateur côté client |
| Valeurs absentes | Champ présent avec `null` dans les réponses (schéma stable) ; dans les `PATCH`, un champ absent n'est pas modifié, `null` efface |
| Énumérations | Valeurs techniques anglaises (`archived`, `documented_fact`) ; libellés traduits côté client |
| Langue des messages | `Accept-Language` (défaut `fr`) pour `title` et `detail` des erreurs et les libellés renvoyés par le serveur |
| Ressources | Au pluriel (`/documents`, `/pages`) ; sous-ressources pour les liens forts (`/documents/{id}/pages`) |
| Actions métier | `POST /<ressource>/{id}/<action>` (`/pages/{id}/archive`, `/documents/{id}/seal`) ; **jamais** un `PATCH state=…` |
| Opérations de collection ou variantes | Suffixe `:<verbe>` (`/pages/{id}/archive:preview`, `/documents/{id}/pages:reorder`, `/audit:verify`) 🔷 API-01 |
| Traitements longs | `202 Accepted` + ressource d'état à interroger (`Location`) ; jamais de requête HTTP qui attend un OCR ou une conversion |
| Corrélation | `X-Request-Id` accepté ou généré, renvoyé dans chaque réponse et propagé aux tâches |
| Taille des requêtes | 1 Mio par défaut pour le JSON ; les fichiers passent par téléversement présigné (§8.5), jamais dans le corps d'une requête API |
| Compression | `gzip` / `br` négociés par le proxy |
| CORS | Privée : origine de la PWA uniquement, avec en-têtes autorisés listés ; publique : `GET` ouverts (`*`), `POST /public/v1/reports` limité à l'origine du portail |
| Cache | Privée : `Cache-Control: no-store` ; publique : `public, s-maxage=300` + `Surrogate-Key: pub-<publication_id>` (purge par publication) + `ETag` |
| Limitation de débit | Proxy + middleware (§10.4) ; réponse `429` avec `Retry-After` |
| En-têtes de sécurité | Posés par le proxy (CSP, HSTS, `X-Content-Type-Options`, `Referrer-Policy`) ; détails dans `SECURITY_MODEL.md` |

### 2.1 Codes HTTP utilisés

| Code | Usage |
|---|---|
| `200` | Lecture ou action réussie avec corps |
| `201` | Création ; en-tête `Location` |
| `202` | Traitement asynchrone accepté ; corps = état initial + `Location` de suivi |
| `204` | Suppression ou action sans corps |
| `400` | Requête mal formée (JSON invalide, en-tête obligatoire absent) |
| `401` | Non authentifié ou jeton invalide |
| `403` | Action interdite sur une ressource **que l'utilisateur peut lire** 🔷 API-02 |
| `404` | Ressource inexistante **ou** inaccessible (jamais de distinction, §5.6 du dossier) |
| `409` | Conflit d'état métier (page scellée, document scellé, jeton obsolète, transition interdite, clé d'idempotence réutilisée avec un autre corps) |
| `412` | Version obsolète (`If-Match` ne correspond plus) |
| `413` | Corps trop volumineux |
| `415` | Type de contenu non pris en charge |
| `422` | Validation des champs ou précondition métier non remplie (contrôles d'archivage, périmètre non archivé, consentement manquant) |
| `428` | `If-Match` ou `Idempotency-Key` obligatoire et absent |
| `429` | Trop de requêtes |
| `500` | Erreur interne (sans détail), identifiée par `X-Request-Id` |
| `503` | Service indisponible (maintenance, dépendance en panne) avec `Retry-After` |

---

## 3. Authentification et contexte d'organisation

### 3.1 API privée

- `Authorization: Bearer <jwt>` émis par Keycloak (Authorization Code + PKCE côté PWA). Le serveur vérifie la signature (JWKS mis en cache), `iss`, `aud`, `exp`, `nbf`.
- Les **rôles ne sont pas lus dans le jeton** : l'API charge l'utilisateur et ses adhésions en base à chaque requête (cache court par requête).
- Premier appel d'un utilisateur inconnu : provisionnement juste à temps (`USER_PROVISIONED`) et adhésion `visitor` à l'organisation principale ✅.
- `X-Organization-Id: <uuid>` **obligatoire** sur toutes les routes d'organisation (tout sauf `/me`, `/health`, `/platform/*`). Il doit correspondre à une adhésion active, sinon `404` (organisation inconnue pour cet utilisateur, adhésion révoquée ou autre organisation : même corps). Absent → `400 ORGANIZATION_REQUIRED` ; mal formé → `422 VALIDATION_ERROR`. L'authentification est vérifiée avant l'en-tête (`401` d'abord). Une adhésion active sans rôle donne un contexte sans aucune permission.
- Les routes `/api/v1/platform/*` exigent un rôle de plateforme et **refusent** l'en-tête `X-Organization-Id` (contexte de plateforme, DB-04).
- Jeton expiré → `401` avec `WWW-Authenticate: Bearer error="invalid_token"` ; la PWA rafraîchit et rejoue.

### 3.2 API publique

Aucune authentification en phase 1. Aucun cookie n'est lu ni posé par `public-api`.

---

## 4. Erreurs

Format RFC 9457 `application/problem+json`, enrichi :

```json
{
  "type": "/problems/page-sealed",
  "title": "La page est archivée et ne peut plus être modifiée",
  "status": 409,
  "code": "PAGE_SEALED",
  "detail": "La page 12 a été archivée le 23/11/2026.",
  "instance": "/api/v1/pages/0193a1b2-…",
  "request_id": "req_01JD…",
  "errors": []
}
```

| Champ | Règle |
|---|---|
| `type` | URI relative stable dérivée du code (`/problems/<code-en-kebab>`), permise par la RFC 9457 §3.1.1 (ADR 0011) |
| `title` | Libellé court traduit, stable pour un code |
| `status` | Code HTTP |
| `code` | Code métier stable (§13) ; **c'est lui que le client teste**, jamais `title` ni `detail` |
| `detail` | Message traduit pour l'utilisateur ; **jamais** de contenu documentaire d'une ressource inaccessible, de trace technique ni de requête SQL |
| `errors` | Liste d'erreurs de champ `{ "field": "title", "code": "REQUIRED", "message": "…" }` pour `422 VALIDATION_ERROR` |
| Champs d'extension | Autorisés et documentés par code : `checks` (contrôles en échec), `draft_page_ids`, `server_version`, `retry_after` |

Un `404` renvoie toujours `code = NOT_FOUND`, que la ressource n'existe pas ou soit inaccessible ; le corps est identique dans les deux cas.

---

## 5. Idempotence et concurrence

### 5.1 `Idempotency-Key`

| Règle | Détail |
|---|---|
| Où | Accepté sur tout `POST` qui crée ou agit ; **obligatoire** (`428 IDEMPOTENCY_KEY_REQUIRED` sinon) sur : `/pages/{id}/archive`, `/documents/{id}/pages:archive`, `/documents/{id}/seal`, `/publication-requests/{id}/authorize`, `/imports/{id}/accept`, `/publications/{id}/withdraw`, `/withdrawal-requests/{id}/approve`, `/sync/drafts`, `/uploads` |
| Format | 8 à 128 caractères ; la PWA utilise un UUIDv7 |
| Portée | Par utilisateur (`user_id`, `key`) |
| Même clé + même corps | Même statut et même corps que la première réponse (même après coupure réseau) |
| Même clé + corps différent | `409 IDEMPOTENCY_KEY_REUSED` |
| Durée | 7 jours |
| Stockage | Dans la **même transaction** que l'action (`ARCHITECTURE.md` §8.1) |

Précisions (E2.5, `core.idempotency`) :

- « Même requête » = même méthode, même chemin concret, même organisation active (`X-Organization-Id`) et mêmes octets de corps (`request_hash`, SHA-256). La même clé sur un autre endpoint ou dans une autre organisation est aussi `409 IDEMPOTENCY_KEY_REUSED`.
- Clé mal formée (hors 8 à 128 caractères ASCII visibles) → `422 VALIDATION_ERROR`, champ `Idempotency-Key`, code `INVALID`.
- La clé est lue après l'authentification et avant l'endpoint : un rejeu renvoie la réponse stockée (statut, corps et `Location`) sans réexécuter l'action ni revérifier les droits (la clé appartient à l'utilisateur).
- Seules les réponses de succès (2xx) sont stockées : une erreur annule l'action, et la même clé peut être renvoyée ensuite (l'action est rejouée).
- Deux requêtes simultanées avec la même clé : une seule action est validée ; l'autre est annulée et reçoit la réponse de la première (ou `409` si son corps diffère).
- Purge quotidienne des clés de plus de 7 jours : `core.purge_idempotency_keys` (01:15).
- Appliquée en E2.5a à `POST /audit:verify` et `POST /platform/audit:verify`, en E2.5b à `POST /organizations/{org_id}/invitations` et `POST /me/invitations/{id}:accept` (acceptée) ; les endpoints de la liste « obligatoire » la déclarent à leur epic. Rejouer une acceptation avec sa clé renvoie le `200` initial (sans la clé, l'invitation n'est plus en attente : `404`) ; rejouer une invitation ne renvoie pas l'e-mail de première connexion.
- PWA (E2.5b, `apps/web/src/api/`) : l'intercepteur du client ajoute un UUIDv7 à tout `POST` qui n'en porte pas. Une clé désigne une **intention** de l'utilisateur, pas une requête : les écrans la créent une fois (`useIdempotencyKey`) et la renvoient à chaque nouvel essai (nouvel essai automatique de TanStack Query sur panne réseau ou `5xx`, nouveau clic après une réponse perdue) ; elle est renouvelée après un succès ou quand la requête change (sinon `409`).

### 5.2 Concurrence optimiste

- Toute ressource modifiable par `PATCH` (document, page brouillon, bloc brouillon, demande de publication en `draft`, paramètres d'organisation) renvoie un en-tête `ETag` fort.
- `PATCH` et `DELETE` de ces ressources exigent `If-Match` : absent → `428 PRECONDITION_REQUIRED` ; différent → `412 VERSION_CONFLICT` avec `server_version` (l'ETag actuel).
- 🔷 **API-03** — L'ETag est dérivé de `(id, updated_at)` de la ressource racine (une page inclut ses blocs : modifier un bloc change l'ETag de la page).
- Pas de collaboration temps réel en phase 1 : le second éditeur reçoit `412` et l'interface propose de recharger.

---

## 6. Pagination, filtres, tri

| Sujet | Règle |
|---|---|
| Pagination | Par curseur opaque signé : `?limit=50&cursor=<opaque>` → `{ "items": [...], "next_cursor": "…" \| null }` |
| `limit` | Défaut 50, maximum 200 (100 pour la recherche) |
| Compteurs | `total_estimate` seulement là où c'est documenté ; toujours calculé **dans la requête filtrée par les droits** (INV-4, INV-9) ; jamais de compteur exact global |
| Filtres | Paramètres de requête nommés (`state`, `document_id`, `from`, `to`, `q`) ; dates `YYYY-MM-DD` |
| Tri | `?sort=<champ>` ou `-<champ>` parmi une liste fermée par endpoint ; défaut documenté |
| Curseur invalide ou expiré | `400 INVALID_CURSOR` |

---

## 7. Objets communs

Schémas réutilisés (noms des composants OpenAPI entre parenthèses). Les exemples montrent la forme ; le schéma exact est celui de `contracts/`.

```json
// UserRef
{ "id": "0193…", "display_name": "A. Mabiala", "orcid": null }

// TrustBadges — toujours ensemble (<ContentBadges>)
{ "status": "documented_fact", "origin": "human", "validation_level": "proposed",
  "validated_by": null, "validated_at": null }

// SealInfo — page archivée (<SealBadge>)
{ "sealed_hash": "9f86d081…0a08", "sealed_hash_short": "9f86d081", "archived_at": "2026-11-23T10:14:03.512345Z",
  "archived_by": { "id": "…", "display_name": "…", "orcid": null }, "manifest_version": 1 }

// SourceRef
{ "id": "…", "source_type": "oral_source", "type_confirmed": true, "reference_text": "Entretien avec …, 2025",
  "url": null, "archived_page": { "document_id": "…", "number": 4, "citation": "…" }, "locator": "min. 12:30",
  "author_identified": true, "date_known": true }

// DateInfo
{ "start": "1958-01-01", "end": "1958-12-31", "precision": "year" }

// Citation (H-18)
{ "text": "Mouyondzi, page 12, archivée le 23/11/2026", "public_identifier": "labo-histoire-mouyondzi/mouyondzi/p/12" }

// CursorPage<T>
{ "items": [], "next_cursor": null }
```

### 7.1 Document

```json
{
  "id": "0193…", "slug": "mouyondzi", "title": "Mouyondzi", "description": "…",
  "author": { "id": "…", "display_name": "…", "orcid": null },
  "is_institutional": false, "origin": "direct", "state": "archived",
  "internal_visibility": "org", "language": "fr", "category": "histoire", "doc_type": "fonds",
  "continues_document_id": null, "next_page_number": 13,
  "sealed_at": null, "sealed_by": null,
  "counts": { "archived_pages": 12, "draft_pages": 3, "withdrawn_pages": 0 },
  "can": { "add_page": true, "seal": false, "publish": true, "invite": true, "archive_pages": true },
  "created_at": "…", "updated_at": "…"
}
```

🔷 **API-04** — L'objet `can` indique les actions permises **pour l'utilisateur courant** (calculées par `AccessPolicy`), pour que l'interface n'affiche que les boutons utiles. Il ne remplace jamais la vérification serveur.

`can.archive_pages` (archivage groupé, §9.3) est vrai si la personne détient `page.archive` sur le document (jamais un contributeur invité, H-08), si le document n'est pas scellé et si l'organisation n'a pas désactivé `archiving.allow_bulk_archive`. Il ne dit pas s'il reste des pages en construction : voir les compteurs.

### 7.2 Page et blocs

```json
{
  "id": "0193…", "document_id": "…", "state": "archived", "number": 12, "draft_position": null,
  "title": "Le marché de 1958", "section_label": null,
  "date": { "start": "1958-01-01", "end": "1958-12-31", "precision": "year" },
  "author_label": "Collecte communautaire", "unsourced_accepted": false,
  "corrects_page_id": null, "corrects_page": null,
  "errata": [ { "page_id": "…", "number": 57 } ],
  "seal": { "sealed_hash": "…", "sealed_hash_short": "…", "archived_at": "…", "archived_by": { }, "manifest_version": 1 },
  "withdrawal": null,
  "blocks": [
    {
      "id": "…", "position": 1, "type": "text",
      "text_content": { "type": "doc", "content": [] }, "text_plain": "…",
      "file": null, "caption": null, "language": "fr",
      "trust": { "status": "documented_fact", "origin": "human", "validation_level": "proposed",
                 "validated_by": null, "validated_at": null },
      "sensitivity": "none", "unsourced": false,
      "sources": [ { "id": "…", "source_type": "oral_source", "reference_text": "…", "locator": null } ],
      "consents": []
    },
    {
      "id": "…", "position": 2, "type": "image",
      "text_content": null, "text_plain": null,
      "file": { "id": "…", "media_type": "image/tiff", "size_bytes": 48211331, "sha256": "…",
                "thumbnail_url": "…(présignée 60 s)", "light_url": "…(présignée 60 s)" },
      "caption": "Le marché un samedi", "language": "fr",
      "trust": { }, "sensitivity": "identifiable_person", "unsourced": true, "sources": [],
      "consents": [ { "id": "…", "consent_type": "image_rights", "scope": "archive_and_publish", "valid": true } ]
    }
  ],
  "recognized_text": { "status": "ready", "engine": "tesseract-5.4:fra", "quality_score": 0.91 },
  "citation": { "text": "Mouyondzi, page 12, archivée le 23/11/2026", "public_identifier": null },
  "can": { "edit": false, "archive": false, "create_erratum": true, "request_withdrawal": true },
  "created_at": "…", "updated_at": "…"
}
```

Règles : `seal` et `citation` sont `null` pour un brouillon ; `can.archive` n'est vrai que pour un brouillon d'un document non scellé et pour qui a `page.archive` (jamais un contributeur invité, H-08) ; le nom et l'ORCID de `seal.archived_by` sont ceux du profil actuel, et `citation.text` reprend le titre actuel du document (le numéro et la date ne changent pas) ; `withdrawal` contient la mention publique pour une page `withdrawn` (`{ "withdrawn_at", "public_notice", "quarantine_read", "content_erased" }`, champ facultatif, `null` sinon ; E12.4b3 ; `content_erased` vrai après l'effacement cryptographique, et `quarantine_read` faux alors pour tous, E12.4c, ADR 0091), et le contenu des blocs est alors **omis** pour qui n'est pas l'un des deux approbateurs de la demande (quarantaine, `quarantine_read` vrai pour eux, lecture journalisée `PAGE_QUARANTINE_READ`) ; le lien d'un fichier d'une page retirée répond `404` aux autres ; `unsourced` ignore les sources qui désignent une page retirée (décision C, ADR 0090) ; le nom des personnes concernées par un consentement n'est renvoyé qu'aux rôles `consent.manage`.

---

## 8. API privée — catalogue

Colonnes : **Permission** (voir `SECURITY_MODEL.md`) · **Idem.** = `Idempotency-Key` (O obligatoire, A acceptée) · **If-Match** requis · **Succès** · **Erreurs métier principales** (en plus de `401`, `404`, `422 VALIDATION_ERROR`). Toutes les routes sont préfixées par `/api/v1`.

### 8.1 Session, organisations, membres

| Méthode | Chemin | Permission | Idem. | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|
| GET | `/me` | authentifié | | 200 | | Profil, adhésions et rôles par organisation, organisation par défaut, rôles de plateforme |
| PATCH | `/me` | authentifié | | 200 | | `display_name`, `orcid`, `locale` |
| GET | `/organizations/{org_id}` | membre | | 200 | | Détails, profil public ; `settings` seulement pour `org_admin` |
| PATCH | `/organizations/{org_id}` | `org_admin` | | 200 | `412` | `settings`, profil public (If-Match) ; `ORG_SETTINGS_UPDATED` |
| GET | `/organizations/{org_id}/members` | `org.members.manage` | | 200 | | Membres et rôles (curseur) |
| POST | `/organizations/{org_id}/invitations` | `org.members.manage` | A | 201 | `MEMBER_ALREADY_EXISTS` | `{ "email", "roles": [...] }` → compte d'identité + e-mail d'invitation |
| POST | `/me/invitations/{id}:accept` | destinataire | A | 200 | | Accepte une invitation : adhésion et rôles (H-28) |
| PUT | `/organizations/{org_id}/members/{user_id}/roles` | `org.members.manage` | | 200 | `LAST_ORG_ADMIN` 🔷 API-05 | Remplace les rôles |
| DELETE | `/organizations/{org_id}/members/{user_id}` | `org.members.manage` | | 204 | `LAST_ORG_ADMIN` | Révoque l'adhésion |
| GET | `/notifications?unread=true` | authentifié | | 200 | | Notifications de l'organisation active (DB-20) |
| POST | `/notifications/{id}/read` | destinataire | | 204 | | Marque comme lue |

Précisions (E1.5b) :

- `GET /me` est lu dans le périmètre personnel (H-25) : `id`, `display_name`, `email`, `orcid`, `locale`, `memberships` (adhésions **actives**, les plus anciennes d'abord : `organization {id, slug, name, is_main}` et `roles`), `default_organization_id`, `platform_roles`. `pending_invitations` : invitations en attente adressées au compte, non expirées, les plus anciennes d'abord (`id`, `organization {id, slug, name, is_main}`, `roles`, `expires_at`), E1.5e.
- `default_organization_id` (🟡 H-29, ADR 0017) : aucune préférence n'est enregistrée en phase 1 ; c'est la plus ancienne adhésion active **avec au moins un rôle** hors organisation principale, sinon l'organisation principale, sinon `null`.
- `PATCH /me` ne modifie que les champs envoyés ; `display_name` est normalisé (espaces) et compris entre 1 et 200 caractères, `orcid` est vérifié (format et clé ISO 7064, `null` le retire), `locale` ∈ {`fr`, `en`} (H-16). `email` n'est pas modifiable (il vient de Keycloak). Champ inconnu ou `null` sur `display_name`/`locale` → `422`. Pas d'`If-Match` : le profil n'est pas une ressource partagée. Opération `USER_PROFILE_UPDATED` (journalisée dès E2).
- `GET /organizations/{org_id}` exige `X-Organization-Id` = `org_id` (une requête, un contexte) : toute autre organisation, même dont l'utilisateur est membre, répond `404`. `settings` vaut `null` sauf si `org.settings.manage` est exercée **avec** second facteur (SEC-01) ; la réponse porte `can {manage_members, manage_settings}` (API-04).

Précisions (E1.5d) :

- `GET /organizations/{org_id}/members` exige `X-Organization-Id` = `org_id` (sinon `404`) puis `org.members.manage` exercée **avec** second facteur (`403 MFA_REQUIRED` sinon, `403 FORBIDDEN_ACTION` pour un membre sans la permission). Adhésions **actives** seulement, triées par date d'adhésion puis identifiant ; chaque élément : `user_id`, `display_name`, `email`, `roles` (codes techniques), `joined_at`. `?limit=` (défaut 50, maximum 200) et `?cursor=` ; le curseur est lié à l'organisation (rejoué ailleurs : `400 INVALID_CURSOR`).
- `PUT …/members/{user_id}/roles` et `DELETE …/members/{user_id}` : mêmes contrôles que la liste ; membre inconnu, révoqué ou d'une autre organisation → `404`. Corps du `PUT` : `{ "roles": [...] }` (au plus 16 codes, doublons ignorés, liste vide admise) ; il **remplace** les rôles et renvoie le membre. Rôles admis : portée `organization` de la table `role`, phase courante (`validator` refusé en phase 1), `visitor` dans l'organisation principale seulement ; sinon `422` sur `roles`. `DELETE` pose `revoked_at` et supprime les rôles de l'adhésion (une invitation ultérieure repart sans rôle). Les deux opérations prennent un verrou consultatif par organisation : l'organisation garde toujours au moins un `org_admin` actif (`409 LAST_ORG_ADMIN`, API-05), y compris quand deux administrateurs se retirent en même temps. Accorder un rôle sensible place le compte dans le groupe Keycloak `mfa-required` avant la validation (`503` sans écriture si Keycloak ne répond pas) ; le compte n'en est jamais retiré automatiquement (🟡 H-30, ADR 0018). Opérations `ROLE_GRANTED`, `ROLE_REVOKED`, `MEMBERSHIP_REVOKED` (journalisées dès E2).

Précisions (E1.5e, 🟡 H-28, ADR 0016) :

- `POST /organizations/{org_id}/invitations` : mêmes contrôles que la liste des membres (`404` si `org_id` n'est pas l'organisation active, `403 MFA_REQUIRED` ou `FORBIDDEN_ACTION`) et mêmes règles de rôles que `PUT …/roles` (`422` sur `roles`). `email` est ramenée en minuscules (`422` sur `email` si ce n'est pas une adresse). Un membre actif, reconnu par son compte Keycloak ou son adresse, donne `409 MEMBER_ALREADY_EXISTS`. Le compte Keycloak est trouvé ou créé avant toute écriture (`503` sans écriture si Keycloak ne répond pas) ; un rôle sensible le place aussitôt dans le groupe `mfa-required`. Réinviter la même adresse met à jour l'invitation en attente, même expirée (nouvelle échéance), et renvoie le **même** `id`. L'e-mail de première connexion (lien valable 3 jours) part après la validation, et seulement si le compte n'a pas terminé sa configuration. Un compte déjà actif reçoit à la place un court e-mail de Kimoko (E2.6c) : l'événement `ActiveAccountInvited`, écrit avec l'invitation, est traité par `identity.on_active_account_invited` (`worker-default`), qui écrit seulement si l'invitation est encore en attente et valable, dans la langue du compte (français s'il ne s'est jamais connecté à Kimoko), avec le nom de l'organisation, l'échéance et un lien vers l'application ; ni rôles, ni lien d'action. Réponse `201` : `id`, `email`, `roles`, `expires_at` (14 jours par défaut, paramètre `invitation.ttl_days`). Opération `USER_INVITED`.
- `POST /me/invitations/{id}:accept` : lu dans le périmètre personnel, sans `X-Organization-Id`. Une invitation inconnue, expirée, déjà acceptée ou destinée à un autre compte donne `404`. L'adhésion est créée ou réactivée, et les rôles de l'invitation sont accordés. Réponse `200` : l'adhésion, au format d'un élément de `memberships` de `GET /me`. Opération `INVITATION_ACCEPTED`.

Précisions (E2.6a, DB-20) :

- `GET /notifications` : notifications de l'organisation active **adressées à l'appelant** seulement (filtre SQL + RLS restrictive), les plus récentes d'abord (`created_at`, `id` décroissants), pagination par curseur lié à l'organisation, à l'utilisateur et au filtre (`unread=true` : non lues seulement ; un curseur d'un autre filtre → `400 INVALID_CURSOR`). Aucune permission de la matrice : être membre de l'organisation active suffit (sinon `404`). Élément : `id`, `kind` (code, clé i18n côté client), `object_type`, `object_id`, `params` (identifiants et paramètres i18n, jamais de contenu), `created_at`, `read_at`.
- `POST /notifications/{id}/read` : `204` ; déjà lue → `204` et la première date est gardée ; inconnue, adressée à un autre membre ou d'une autre organisation → `404`. Ni la lecture ni la purge ne sont journalisées (aucune opération au catalogue) ; l'opération qui a produit la notification l'est par son producteur.

### 8.2 Documents

| Méthode | Chemin | Permission | Idem. | If-Match | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|---|
| GET | `/documents?mine=&state=&q=&sort=` | `document.read` | | | 200 | | « Mes documents » et documents lisibles de l'organisation |
| POST | `/documents` | `document.create` | A | | 201 | `SLUG_TAKEN` | Crée un document (P1) |
| GET | `/documents/{id}` | `document.read` | | | 200 | | Détail + compteurs + `can` |
| PATCH | `/documents/{id}` | auteur ; `org_admin` (institutionnel) | | ✔ | 200 | `DOCUMENT_SEALED`, `SLUG_FROZEN` | Titre, description, catégorie, type, langue, `internal_visibility`, `continues_document_id`, `slug` (DOM-01) |
| POST | `/documents/{id}/seal` | `document.seal` | O | | 200 | `DRAFT_PAGES_REMAIN`, `NO_ARCHIVED_PAGE`, `SEAL_CONFIRMATION_INVALID`, `IMPORT_IN_PROGRESS`, `DOCUMENT_SEALED` | Scelle (P6) — §9.5 |
| GET | `/documents/{id}/members` | auteur, `org_admin` | | | 200 | | Contributeurs invités |
| POST | `/documents/{id}/members` | `document.invite` | A | | 201 | `DOCUMENT_SEALED` | `{ "user_id" }` ou `{ "email" }` |
| DELETE | `/documents/{id}/members/{user_id}` | `document.invite` | | | 204 | | Retire un contributeur |
| GET | `/documents/{id}/timeline?from=&to=` | `document.read` | | | 200 | | Pages archivées datées, ordre chronologique, puis non datées (P8 côté privé) |
| POST | `/documents/{id}/exports` | `document.export` (auteur, `archivist`) | A | | 202 | `NO_ARCHIVED_PAGE`, `EXPORT_IN_PROGRESS` | Export autonome BagIt (fichiers, manifestes, Dublin Core / PREMIS, `verify_export.py`) ; `EXPORT_CREATED` |
| GET | `/exports/{id}` | demandeur | | | 200 | | État et lien de téléchargement signé de 60 s, servi par l'API, quand prêt 🔷 API-06 (ADR 0093) |
| GET | `/exports/content/{token}` | lien signé (60 s), droits relus | | | 200 | | ZIP déchiffré en flux ; `404` pour tout refus |
| GET | `/documents/{id}/audit?operation=&from=&to=` | `audit.read` | | | 200 | | Journal du document (sans contenu) |

Précisions de la réalisation (E4.2) : `GET /documents` filtre par droits **dans la requête** (INV-4) ; un document sans page archivée (`in_construction`) n'est listé et lisible que par son auteur et ses invités actifs, jamais par un autre auteur, un archiviste ou un administrateur (R1, DOM-12) ; un document archivé ou scellé est lisible par les auteurs de l'organisation s'il est `org`, par ses invités, archivistes et administrateurs dans tous les cas (H-21, SEC-02). Tri `sort` ∈ `updated` (défaut), `created`, `title` ; `q` cherche dans le titre ; `mine=true` limite aux documents dont l'appelant est l'auteur ; le curseur est lié à la requête (`INVALID_CURSOR` sinon). `POST /documents` accepte `Idempotency-Key` (la réponse rejouée garde l'`ETag`) ; le `slug` est déduit du titre (`-2`, `-3`… en cas de collision) ou fourni (`SLUG_TAKEN` s'il existe) ; `is_institutional` exige le rôle `archivist` ou `org_admin` (DOM-04) ; `continues_document_id` doit viser un document lisible de l'appelant (sinon `422`). `GET` et `PATCH` renvoient un `ETag` ; `PATCH` exige `If-Match` (`428`, `412 VERSION_CONFLICT` + `server_version`), n'accepte que les champs envoyés, refuse tout sauf `internal_visibility` sur un document scellé (`DOCUMENT_SEALED`) et le changement de `slug` après la première page archivée (`SLUG_FROZEN`). Le détail porte `pages` (archivées, brouillons visibles de l'appelant) et `can.update`. Un archiviste n'a pas `document.update` (matrice §5.3) : seul l'auteur (rôle `author`) et l'administrateur d'un fonds institutionnel modifient. Journal : `DOCUMENT_CREATED`, `DOCUMENT_UPDATED` (noms des champs, jamais leur contenu).

Précisions de la réalisation (E4.6, contributeurs) : `GET`, `POST` et `DELETE …/members` exigent `document.invite` sur un document lisible (`404` sinon : un document en construction reste hors de portée de l'administrateur, DOM-12). On n'invite qu'un membre actif, jamais soi-même ni l'auteur (H-36, ADR 0027) : `422` `UNKNOWN_MEMBER`, `CANNOT_INVITE`, `ALREADY_INVITED`. `GET` renvoie `{ "items": [{ user_id, display_name, invited_by, invited_at }] }`, sans adresse. Le détail d'un document porte `can.invite`. Journal : `GUEST_INVITED`, `GUEST_REVOKED`.

Précisions de la réalisation (E8.4, lien « suite ») : `PATCH /documents/{id}` refuse `continues_document_id` quand la chaîne des suites, suivie depuis la cible, retombe sur le document (lui-même, boucle de deux maillons ou plus) : `422 VALIDATION_ERROR`, `errors[0]` = `{ field: "continues_document_id", code: "CYCLE" }`. La chaîne est parcourue dans toute l'organisation, sans filtre de droits (la réponse est un oui ou un non, jamais un contenu) ; un trigger répète le contrôle sous verrou consultatif, pour que deux `PATCH` concurrents ne ferment pas une boucle. Une cible illisible, inexistante ou d'une autre organisation reste un `422` `INVALID` identique (la cible est dans le corps, pas dans l'URL) ; le `404` désigne le document de l'URL. Le détail `GET /documents/{id}` gagne `continues` (`{ id, slug, title, state }` ou `null` si le prédécesseur n'est pas lisible ; `continues_document_id` reste inchangé) et `followed_by` (liste de `{ id, slug, title, state }` des documents lisibles qui le continuent, filtrée par les droits dans la requête avant tri et limite — INV-4 —, du plus ancien au plus récent, 50 au plus, sans compteur ni unicité : un document peut avoir plusieurs suites). Un document scellé peut être continué ; son propre lien reste figé (`DOCUMENT_SEALED`). Journal : aucune nouvelle opération (`DOCUMENT_CREATED`, `DOCUMENT_UPDATED`).

Précisions de la réalisation (E8.3, chronologie) : `GET /documents/{id}/timeline?from=&to=&limit=&cursor=` exige `document.read` sur le document (`404` sinon, y compris pour un document `restricted` d'un autre auteur ou d'une autre organisation). Elle ne renvoie que des pages **archivées** : jamais de brouillon, même à son auteur (INV-9) ; les pages retirées en sont absentes jusqu'à E12 (H-02). Ordre : les pages datées par `page_date_start` puis numéro, ensuite les pages non datées par numéro, dans le même flux paginé (`{ items, next_cursor }`, éléments au format `PageOut` de la liste des pages, sans blocs). `from` et `to` (`YYYY-MM-DD`, facultatifs) gardent les pages datées dont la période chevauche l'intervalle (`coalesce(page_date_end, page_date_start) >= from` et `page_date_start <= to`) et écartent les non datées ; `from` postérieur à `to` → `422 VALIDATION_ERROR` sur `from`. Le curseur est lié à l'organisation, à l'appelant, au document et à la période (`400 INVALID_CURSOR` sinon). Lecture : rien n'est journalisé. Écart signalé : le catalogue initial disait « pages archivées datées » ; les non datées sont ajoutées en fin de flux (décision de Gael, 19/12/2026).

Précisions de la réalisation (E13.4b1, export autonome, ADR 0093) : `POST /documents/{id}/exports` n'a pas de corps ; `404` si le document n'est pas lisible, `403` sans `document.export`, `409 NO_ARCHIVED_PAGE`, `409 EXPORT_IN_PROGRESS` (un export en cours par document et par demandeur). Réponse `202` et en-tête `Location` : `{ id, document_id, state, requested_at, ready_at, expires_at, size_bytes, sha256, error_code, download }`. `state` vaut `requested`, `building`, `ready`, `failed`, `expired` ou `revoked`. `GET /exports/{id}` répond `404` à tout autre que le demandeur, archiviste et administrateur compris. `download` (`{ url, expires_at }`) n'est présent que pour un export `ready` non expiré ; chaque lecture donne un nouveau lien. `sha256` et `size_bytes` sont ceux du ZIP en clair. `failed` porte `error_code` : `EXPORT_INTEGRITY_FAILED`, `EXPORT_TOO_LARGE`, `EXPORT_TIMED_OUT` (demande restée sans suite, E13.4b2), `FORBIDDEN_ACTION` (droit perdu depuis la demande) ou `NO_ARCHIVED_PAGE` ; ces valeurs sont des états de l'export, pas des réponses d'erreur. Écart à API-06 : le lien n'est pas une URL S3 présignée ; `GET /exports/content/{token}` ne demande pas de session, vérifie la signature et l'échéance, puis relit en base l'adhésion, `document.read`, `document.export` et l'état de l'export. Pas de reprise partielle (`Range`). Journal : `EXPORT_CREATED`, `EXPORT_FAILED`, et `FILE_ACCESSED` (rôle `export_package`) à chaque téléchargement.

Fin de vie d'un export (E13.4b2, ADR 0093) : un export `ready` passe à `expired` après `export.ttl_days` (7 jours par défaut, compté depuis `ready_at` : `expires_at` ne change plus ensuite), et à `revoked` quand une page du document est retirée, avec ou sans effacement ; le paquet est alors supprimé. `GET /exports/{id}` montre l'état, sans `download` ; un lien déjà donné répond `404`. Une demande encore `requested` après `export.request_timeout_hours` (24 heures par défaut) passe à `failed` avec `EXPORT_TIMED_OUT` : une nouvelle demande est alors possible. Journal : `EXPORT_EXPIRED`, `EXPORT_REVOKED`, `EXPORT_FAILED`.


### 8.3 Pages et blocs

| Méthode | Chemin | Permission | Idem. | If-Match | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|---|
| GET | `/documents/{id}/pages?state=` | `document.read` | | | 200 | | Pages archivées par numéro, puis brouillons visibles par position |
| POST | `/documents/{id}/pages` | `page.draft.write` | A | | 201 | `DOCUMENT_SEALED` | Ajoute un brouillon **à la fin** (P2) ; blocs facultatifs dans le corps |
| GET | `/pages/{id}` | `document.read` | | | 200 | | Page complète (§7.2) |
| PATCH | `/pages/{id}` | `page.draft.write` | | ✔ | 200 | `PAGE_SEALED` | `title`, `date`, `author_label`, `section_label`, `unsourced_accepted` |
| DELETE | `/pages/{id}` | `page.draft.write` | | ✔ | 204 | `PAGE_SEALED` | Supprime un brouillon |
| POST | `/documents/{id}/pages:reorder` | `page.draft.write` | A | | 200 | `REORDER_SET_MISMATCH` | `{ "draft_page_ids": [...] }` : **tous** les brouillons visibles, dans le nouvel ordre (H-07) |
| POST | `/pages/{id}/blocks` | `page.draft.write` | A | ✔ (page) | 201 | `PAGE_SEALED`, `FILE_NOT_CLEAN` | Ajoute un bloc |
| PATCH | `/blocks/{id}` | `page.draft.write` | | ✔ (page) | 200 | `PAGE_SEALED`, `FILE_NOT_CLEAN` | Contenu, légende, langue, sensibilité, `sacred_archive_requested` |
| DELETE | `/blocks/{id}` | `page.draft.write` | | ✔ (page) | 204 | `PAGE_SEALED` | Supprime un bloc |
| POST | `/pages/{id}/blocks:reorder` | `page.draft.write` | | ✔ (page) | 200 | `PAGE_SEALED` | `{ "block_ids": [...] }` |
| POST | `/blocks/{id}/sources` | `page.draft.write` | A | ✔ (page) | 201 | `PAGE_SEALED` | Lie une source existante (`source_id`) ou nouvelle (`source`) + `locator` |
| DELETE | `/blocks/{id}/sources/{source_id}` | `page.draft.write` | | ✔ (page) | 204 | `PAGE_SEALED` | Délie |
| POST | `/blocks/{id}/trust` | voir H-01 / DOM-08 | A | | 200 | `VALIDATION_TRANSITION_FORBIDDEN`, `AI_CANNOT_VALIDATE`, `DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE` | Change statut et/ou niveau de validation avec `reason` ; **fonctionne aussi après archivage** 🔷 API-07 |
| GET | `/blocks/{id}/trust-history` | `document.read` | | | 200 | | Historique `status_change` |
| POST | `/pages/{id}/archive:preview` | `page.archive` | | | 200 | `PAGE_SEALED`, `DOCUMENT_SEALED` | Contrôles R5 + aperçu + jeton — §9.1 |
| POST | `/pages/{id}/archive` | `page.archive` | **O** | | 200 | `ARCHIVE_TOKEN_INVALID`, `ARCHIVE_TOKEN_STALE`, `PAGE_SEALED`, `DOCUMENT_SEALED` | Archive (P3) — §9.2 |
| POST | `/documents/{id}/pages:archive` | `page.archive` | **O** | | 200 | `BULK_ORDER_INVALID`, `DOCUMENT_SEALED` | Archivage groupé (H-07) — §9.3 |
| POST | `/pages/{id}/errata` | `page.draft.write` | A | | 201 | `ERRATUM_TARGET_INVALID`, `DOCUMENT_SEALED` | Crée un brouillon d'erratum en fin de document lié à la page (P7) |
| GET | `/pages/{id}/files/{file_id}:download-url` | `document.read` | | | 200 | | `{ "url", "expires_at" }` (60 s, lien signé vers `/files/content/{token}`, ADR 0022) ; `FILE_ACCESSED` pour un original |
| GET | `/pages/{id}/seal` | `document.read` | | | 200 | `PAGE_NOT_ARCHIVED` | Manifeste (JSON), empreinte, dernier résultat d'intégrité |
| POST | `/pages/{id}/seal:verify` | `document.read` | A | | 202 | `PAGE_NOT_ARCHIVED` | Vérification d'intégrité à la demande (recalcul des empreintes) 🔷 API-08 |
| GET | `/pages/{id}/text` | `document.read` | | | 200 | `PAGE_NOT_ARCHIVED` | Par bloc (dans l'ordre) : texte reconnu courant (moteur, version, qualité, texte, `layout_file_id`) ou `null`, et dérivés les plus récents (`file_id`, `kind`, `media_type`, `size_bytes`). Page retirée : 404. Pas d'URL intégrée (ADR 0046) |
| GET | `/pages/{id}/derived-files/{file_id}:download-url` | `document.read` | | | 200 | | `{ "url", "expires_at" }` (60 s) pour un fichier de positions ou un dérivé de CETTE page, sinon 404 (ADR 0046) |

Précisions de la réalisation (E4.3, pages) : la liste est paginée par curseur et ne montre un brouillon qu'à l'auteur et aux invités actifs, plus, sur un fonds institutionnel, à l'archiviste ou à l'administrateur qui l'a créé (H-33, ADR 0023) ; `draft_position` est le **rang parmi les brouillons visibles** ; `date` vaut `{ start, end, precision }` (`undated` sans dates, sinon `start` obligatoire) ; `pages:reorder` permute les places des brouillons visibles et ne change l'`ETag` que des pages déplacées (aucun `ETag` exigé). Ordre des refus : `404` (invisible), `403`, `428`/`412`, puis `PAGE_SEALED`. Journal : `PAGE_CREATED`, `PAGE_DRAFT_UPDATED` (noms des champs), `PAGE_DELETED_DRAFT`, `PAGE_REORDERED`.

Précisions de la réalisation (E4.4, blocs) : `POST /documents/{id}/pages` accepte `blocks` (200 par page au plus), ajoutés dans la même transaction ; `GET /pages/{id}` renvoie `blocks` (vide pour une page retirée), `sources` et `consents` arrivent en E4.5, `thumbnail_url` et `light_url` avec les copies de présentation. `text_content` est un document ProseMirror au schéma fermé (`SECURITY_MODEL.md` §13.1) ; `text_plain` est calculé par le serveur et refusé en entrée. Toute écriture d'un bloc exige l'`If-Match` **de la page** et renvoie son nouvel `ETag` (`POST` 201, `PATCH` 200 et `reorder` 200 en en-tête, `DELETE` 204 aussi) ; le type d'un bloc ne change pas. Un fichier est attaché seulement s'il a été **téléversé par l'appelant** comme fichier de bloc (sinon `422`, `errors[].code` = `UNKNOWN_FILE`), s'il est sain (`FILE_NOT_CLEAN`) et du type du bloc (`MEDIA_TYPE_MISMATCH`). Statut et validation ne se changent que par `/blocks/{id}/trust` (E4.5). Corps de requête de 1 Mio au plus (`413 PAYLOAD_TOO_LARGE`). Le lien `download-url` est relatif (`/api/v1/files/content/{token}`). Journal : `PAGE_DRAFT_UPDATED` avec `change` (`block_added`, `block_updated`, `block_removed`, `blocks_reordered`).

Précisions de la réalisation (E5.8, sceau, ADR 0039) : `GET /pages/{id}/seal` renvoie `{ page_id, sealed_hash, manifest_version, manifest, integrity: { outcome, checked_at } }` ; `outcome` vaut `ok`, `failed`, `error` (la vérification n'a pas pu aboutir) ou `never_checked`, et **seul `ok` est un succès** ; `manifest` vaut `null` si l'objet conservé n'est pas celui qui a été scellé. L'empreinte SHA-256 du manifeste en JSON canonique (RFC 8785) est égale à `sealed_hash`. `POST .../seal:verify` renvoie `{ page_id, requested_at }` et `Location` : le résultat est celui dont `checked_at` atteint `requested_at`. La tâche recalcule le manifeste, le PDF/A et chaque fichier de bloc, et compare au manifeste les blocs enregistrés en base ; un écart sur un texte est porté par le fichier manifeste. Des demandes antérieures à une vérification concluante ne recalculent rien. Brouillon ou page retirée visible : `409 PAGE_NOT_ARCHIVED` ; page invisible : `404`. Journal : `FIXITY_CHECKED` ou `FIXITY_FAILED` par fichier, au nom du demandeur.

### 8.4 Retrait exceptionnel de page (H-02)

| Méthode | Chemin | Permission | Idem. | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|
| POST | `/pages/{id}/withdrawal-requests` | `page.withdraw.request` | A | 201 | `WITHDRAWAL_ALREADY_OPEN`, `PAGE_NOT_ARCHIVED` | `{ "reason_code", "reason_text", "public_notice", "crypto_shred" }` |
| GET | `/withdrawal-requests?state=open` | `page.withdraw.approve`, demandeur | | 200 | | File des demandes |
| GET | `/withdrawal-requests/{id}` | `page.withdraw.approve`, demandeur | | 200 | | Détail (sans contenu de la page) |
| POST | `/withdrawal-requests/{id}/approve` | `page.withdraw.approve` | **O** | 200 | `WITHDRAWAL_APPROVAL_INVALID`, `WITHDRAWAL_ALREADY_EXECUTED` | Approbation ; la seconde exécute le retrait dans la même transaction (E12.4b, ADR 0089) |
| POST | `/withdrawal-requests/{id}/cancel` | demandeur, `org_admin` | A | 200 | `WITHDRAWAL_ALREADY_EXECUTED` | Annule une demande non exécutée |

### 8.5 Téléversement

| Méthode | Chemin | Permission | Idem. | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|
| POST | `/uploads` | `page.draft.write`, `document.import` ou `consent.manage` selon `purpose` | **O** | 201 | `UNSUPPORTED_MEDIA_TYPE`, `FILE_TOO_LARGE` | §9.9 |
| POST | `/uploads/{id}/parts:refresh` | créateur | | 200 | `UPLOAD_EXPIRED` | Nouvelles URL présignées pour les parts restantes (reprise en connexion faible) 🔷 API-09 |
| POST | `/uploads/{id}/complete` | créateur | A | 202 | `UPLOAD_INCOMPLETE` | Lance la vérification ; `Location: /api/v1/uploads/{id}` |
| GET | `/uploads/{id}` | créateur | | 200 | | `scan_state` (`pending`, `scanning`, `clean`, `infected`, `hash_mismatch`, `rejected_type`), `file_id` quand `clean` |
| GET | `/uploads/{id}/download-url` | créateur | | 200 | | `{ "url", "expires_at" }` (60 s), `404` tant que le fichier n'est pas `clean` ; `FILE_ACCESSED` (E3.5) |
| GET | `/files/content/{token}` | lien signé | | 200 | | Contenu déchiffré en flux ; `nosniff`, `Content-Disposition`, `sandbox` en ligne ; `404` si invalide, expiré ou non sain (ADR 0022) |

### 8.6 Import (R10–R13)

| Méthode | Chemin | Permission | Idem. | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|
| POST | `/imports` | `document.import` | A | 202 | `FILE_NOT_CLEAN`, `DOCUMENT_SEALED`, `IMPORT_IN_PROGRESS`, `VALIDATION_ERROR` (`file_id` : `UNKNOWN_FILE`) | `{ "file_id", "document": { "title", "description" } }` → nouveau document `origin=import` ; ou `{ "file_id", "document_id" }` → ajout à la fin d'un document non scellé (R13) |
| GET | `/imports/{id}` | créateur, `archivist` | | 200 | | État, `page_count`, `archived_pages`, `error_code`, `conversion_engine` ; `404` pour tout autre membre, y compris l'administrateur (INV-5) |
| GET | `/imports/{id}/pages` | créateur, `archivist` | | 200 | | Aperçus page par page (`preview_file_id`, `rendition_file_id`, métadonnées DOM-10 avec leurs valeurs par défaut — `title_is_default`, « non datée », auteur du document —, `reviewed`) ; liste vide avant la fin de la conversion |
| GET | `/imports/{id}/files/{file_id}/download-url` | créateur, `archivist` | | 200 | | Lien signé de 60 s vers une miniature ou une représentation de cet import (`404` pour tout autre fichier, l'original compris) ; contenu par `GET /files/content/{token}` |
| PATCH | `/imports/{id}/pages/{index}` | créateur | | 200 | `IMPORT_NOT_REVIEWABLE` | Métadonnées de la page pendant la revue : `title`, `date`, `sensitivity` (DOM-10) 🔷 API-10 |
| POST | `/imports/{id}/pages/{index}:review` | créateur | | 200 | `IMPORT_NOT_REVIEWABLE` | Marque la page comme vérifiée |
| POST | `/imports/{id}/accept` | créateur | **O** | 202 | `IMPORT_PAGES_NOT_REVIEWED`, `CONSENT_REQUIRED`, `IMPORT_NOT_REVIEWABLE` | `{ "unsourced_accepted": true }` → archive les pages dans l'ordre (R12) — §9.8 |
| POST | `/imports/{id}/reject` | créateur | A | 200 | | Abandon (l'original reste dans `working`, purgé après 30 jours) |

Précisions de la réalisation (E7.3b, revue ; ADR 0050, H-39) : `PATCH`, `:review` et `reject` sont réservés au **créateur** de l'import (l'archiviste lit : `403 FORBIDDEN_ACTION` sur une écriture ; un autre auteur : `404` ; l'administrateur : `403`). Tous les trois exigent `awaiting_review`, sinon `409 IMPORT_NOT_REVIEWABLE`. `PATCH` : `{ "title"?, "date"?, "sensitivity"? }`, champs envoyés seulement (`title: null` rend le titre par défaut, `date: null` la page non datée) ; `sacred` est refusé (`422`, champ `sensitivity`, code `SACRED_NOT_ALLOWED`, INV-12) ; `If-Match` obligatoire (`428`, `412 VERSION_CONFLICT` avec `server_version`) ; toute modification remet `reviewed` à `false`, une requête sans effet ne change rien. L'`ETag` d'une page est le champ `etag` de chaque élément de `GET /imports/{id}/pages` et l'en-tête des réponses du `PATCH` et de `:review` (condensé des champs modifiables et de `reviewed`). `:review` renvoie la page (rejouée, sans effet ni journal). `reject` répond `200` avec l'import (`state = rejected`) ; aucune page n'est créée. Journal : `IMPORT_PAGE_EDITED` (noms des champs), `IMPORT_PAGE_REVIEWED`, `IMPORT_REJECTED`.

Précisions de la réalisation (E7.3c, acceptation ; ADR 0051) : `POST /imports/{id}/accept` est réservé au créateur (même règle que la revue), exige `Idempotency-Key` (`428`) et `awaiting_review` (`409 IMPORT_NOT_REVIEWABLE`). Corps `{ "unsourced_accepted": bool }` (faux par défaut), valable pour toutes les pages. Refus `422` avec les index dans `pages` : `IMPORT_PAGES_NOT_REVIEWED` (page non vérifiée) puis `CONSENT_REQUIRED` (page `identifiable_person` ou `community_knowledge` : aucun consentement ne peut être saisi sur une page qui n'existe pas encore, l'auteur la rédige à la main). Réponse `202` `{ id, state: "accepting", pages_to_archive }` et `Location`. Le traitement `archiving.on_import_accepted` (file `default`) crée puis archive chaque page dans l'ordre, chacune dans ses transactions, avec les droits du créateur relus en base ; `GET /imports/{id}` donne `archived_pages` (pages créées) / `page_count`, puis `accepted` ou `failed` + `error_code`. Journal : `IMPORT_ACCEPTED` (`page_count`) après la dernière page, ou `IMPORT_ACCEPT_FAILED` (`error_code`, `created_pages`) ; `PAGE_CREATED` et `PAGE_ARCHIVED` par page.

### 8.7 Sources et consentements

| Méthode | Chemin | Permission | Idem. | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|
| GET | `/sources?q=&type=` | `document.read` | | 200 | | Recherche de sources de l'organisation |
| POST | `/sources` | `page.draft.write` | A | 201 | `SOURCE_PAGE_NOT_ARCHIVED` | Crée une source (type proposé, référence, lien, renvoi vers une page archivée) |
| GET | `/sources/{id}` | `document.read` | | 200 | | Détail |
| POST | `/sources/{id}/confirm-type` | `source.type.confirm` | A | 200 | | `{ "source_type" }` — l'archiviste confirme ✅ ; `SOURCE_TYPE_CONFIRMED` |
| GET | `/sources/{id}/export?format=ris\|bibtex\|csl-json` | `document.read` | | 200 | | Export bibliographique (`text/plain` ou `application/json`) |
| POST | `/consents` | `consent.manage` | A | 201 | `CONSENT_PROOF_REQUIRED`, `FILE_NOT_CLEAN` | `{ "page_id" \| "block_id", "subject_kind", "subject_label", "consent_type", "scope", "proof_file_id", "given_at", "expires_at", "local_contexts_label" }` |
| GET | `/consents?page_id=&block_id=` | `consent.manage` | | 200 | | Consentements (nom de la personne déchiffré pour ce rôle seulement) |
| POST | `/consents/{id}/revoke` | `consent.manage` | A | 200 | `CONSENT_ALREADY_REVOKED` | Révoque → retrait automatique des publications concernées |

Précisions de la réalisation (E4.5a, sources) : une source n'est vue que de son créateur et de qui lit un bloc la citant (H-34, ADR 0024) ; `POST /sources` exige `source.create` (matrice), et non `page.draft.write`. `SourceRef` porte `archived_page` `{ document_id, number }`, ou `archived_page_hidden: true` sans rien d'autre quand la cible n'est pas lisible (SEC-03) ; la citation et le passage localisé arrivent avec l'archivage. `POST /blocks/{id}/sources` : `source_id` **ou** `source`, 50 sources par bloc ; refus `422` `UNKNOWN_SOURCE`, `ALREADY_LINKED`, `TOO_MANY`, `UNKNOWN_PAGE`. `url` : `http(s)` seulement, jamais récupérée (SEC-12). Les exports bibliographiques (`/sources/{id}/export`) ne sont pas encore livrés. Journal : `SOURCE_CREATED`, `SOURCE_TYPE_CONFIRMED`, `PAGE_DRAFT_UPDATED` (`source_linked`, `source_unlinked`).

Précisions de la réalisation (E4.5b, confiance) : `trust.change` (auteur sur ses documents, archiviste), puis la transition doit exister pour un rôle exercé (`validation_transition_rule`, second facteur compris). `validated_by` n'est renseigné que pour `validated` et `rejected`. Un statut inchangé sans niveau est refusé (`422 UNCHANGED`) ; H-35 (ADR 0025) : le statut d'un bloc qui n'est plus `proposed` est réservé à l'archiviste, et modifier son contenu (raison `content_changed`) ou lui retirer une source (raison `source_removed`) le ramène à `proposed`. `trust-history` renvoie `{ "items": [...] }`, les 200 plus récents. Un bloc de page retirée répond `404`.

Précisions de la réalisation (E4.5c, consentements) : `POST /consents` prend `page_id` **ou** `block_id` et répond **sans** `subject_label` (la réponse est conservée pour les rejeux) ; le nom n'est rendu que par `GET /consents` (`page_id` : la page et ses blocs ; ou `block_id`), réponse `{ "items": [...] }`. La preuve est un fichier « preuve de consentement » téléversé par l'appelant (`422 UNKNOWN_FILE` sinon). `GET /pages/{id}` renvoie les consentements sans nom ni preuve, par bloc et pour la page (`consents`). Un consentement peut être ajouté ou révoqué après l'archivage ; ceux d'un brouillon supprimé disparaissent avec lui (ADR 0026). La lecture du fichier de preuve par l'API arrive avec les contrôles de publication (E10).

### 8.8 Recherche privée (P10)

| Méthode | Chemin | Permission | Succès | Description |
|---|---|---|---|---|
| GET | `/search?q=&document_id=&from=&to=&type=&state=archived\|draft\|all&limit=&cursor=` | `search.private` | 200 | Plein texte sur les pages accessibles — §9.10 |

### 8.9 Publication

| Méthode | Chemin | Permission | Idem. | If-Match | Succès | Erreurs | Description |
|---|---|---|---|---|---|---|---|
| POST | `/publication-requests` | `publication.request` | A | | 201 | `SCOPE_NOT_ARCHIVED` | Crée une demande `draft` (P5) — §9.6 |
| GET | `/publication-requests?document_id=&state=` | `publication.request` | | | 200 | | Liste |
| GET | `/publication-requests/{id}` | `publication.request` | | | 200 | | Détail, périmètre résolu, dernière campagne et ses résultats |
| PATCH | `/publication-requests/{id}` | `publication.request` | | ✔ | 200 | `PUBLICATION_INVALID_TRANSITION` | Périmètre et options tant que `draft` |
| POST | `/publication-requests/{id}/submit` | `publication.request` | A | | 200 | `PUBLICATION_INVALID_TRANSITION` | `draft → awaiting_authorization` |
| POST | `/publication-requests/{id}/authorize` | `publication.authorize` | **O** | | 202 | `DECLARATION_REQUIRED`, `RIGHTS_REQUIRED`, `PUBLICATION_INVALID_TRANSITION` | §9.7 ; lance les contrôles |
| POST | `/publication-requests/{id}/recheck` | `publication.authorize` | A | | 202 | `PUBLICATION_INVALID_TRANSITION` | Nouvelle campagne après correction |
| POST | `/publication-requests/{id}/pages/{page_id}/recheck` | `publication.authorize` | A | | 202 | `PUBLICATION_INVALID_TRANSITION` | Nouvelle campagne d'une page future bloquée (E11.7c, ADR 0081) |
| POST | `/publication-check-results/{id}/override` | `publication.authorize` | **O** | | 200 | `CHECK_NOT_OVERRIDABLE`, `PUBLICATION_INVALID_TRANSITION` | Décision humaine sur un `uncertain` uniquement, `{ "reason" }` (10 à 1000 caractères) |
| POST | `/publication-requests/{id}/cancel` | `publication.request` | A | | 200 | `PUBLICATION_INVALID_TRANSITION` | Depuis `draft`, `awaiting_authorization`, `needs_correction` (DOM-07) |
| GET | `/publications?document_id=&state=` | `document.read` | | | 200 | | Publications effectives |
| GET | `/publications/{id}` | `document.read` | | | 200 | | Détail, pages publiées, lien public |
| PATCH | `/publications/{id}` | `publication.authorize` | | ✔ | 200 | | `expires_at`, `download_terms`, `include_future_pages` |
| POST | `/publications/{id}/withdraw` | `publication.withdraw` | **O** | | 202 | `PUBLICATION_INVALID_TRANSITION` | `{ "reason" }` obligatoire |
| POST | `/publications/{id}/suspend` | `publication.suspend` | A | | 202 | `PUBLICATION_INVALID_TRANSITION` | `{ "reason" }` (modération, H-12) |
| POST | `/publications/{id}/resume` | `publication.suspend` | A | | 202 | `PUBLICATION_INVALID_TRANSITION` | Reprise |
| GET | `/publications/{id}/history` | `document.read` | | | 200 | | Historique (R17) |
| GET | `/publication-reports?state=open` | `org_admin` | | | 200 | | Signalements reçus (H-12) |
| POST | `/publication-reports/{id}/resolve` | `org_admin` | A | | 200 | | `{ "resolution", "action": "none"\|"suspend"\|"withdraw" }` |

Précisions de la réalisation (E10.4a, levée d'un contrôle `uncertain`, ADR 0064) : droits d'`authorize` (autre appelant : `404`, résultat inconnu ou d'une autre organisation : `404`). Corps `{ "reason" }`, 10 à 1000 caractères après suppression des espaces de bord (`422 VALIDATION_ERROR`, champ `reason`) ; `Idempotency-Key` obligatoire (`428`). Réponse `200` : `id`, `overridden` (vrai), `overridden_by`, `overridden_at`, `reason`, `request_id`, `request_state`. Refus `409` : `PUBLICATION_INVALID_TRANSITION` si la demande n'est pas en `needs_correction` ; `CHECK_NOT_OVERRIDABLE` (`extensions.reason` : `not_uncertain`, `not_blocking`, `already_lifted`, `not_latest_run`) si le résultat n'est pas `uncertain` (`failed`, `error` et `skipped` ne se lèvent jamais, INV-11), n'est pas bloquant, est déjà levé ou n'appartient pas à la dernière campagne terminée. Si la campagne est alors prête, la demande passe `needs_correction → checking → ready` dans la même transaction, sinon elle reste en `needs_correction`. Un `recheck` ouvre une campagne dont aucun résultat n'est levé. Journal `PUBLICATION_CHECK_OVERRIDDEN` : identifiants, code de règle, longueur de la raison, états ; jamais le texte. La raison figure dans la réponse (donc dans le rejeu d'idempotence) mais pas dans `GET /publication-requests/{id}`, qui n'expose que `overridden` et `overridable`.

Précisions de la réalisation (E11.7c, pages futures bloquées, ADR 0081) :

- **Levée d'un doute sur une page.** Un résultat de la campagne d'une page future se lève par le même `POST /publication-check-results/{id}/override`, avec les mêmes droits et les mêmes refus `CHECK_NOT_OVERRIDABLE`. La campagne doit être la dernière terminée de la page. La demande et sa publication doivent être `published` (sinon `409 PUBLICATION_INVALID_TRANSITION`), et la demande ne change pas d'état.
  - **Réponse** : en plus, `page_id` et `page_ready`. Si `page_ready` est vrai, `PublicationPageReady` part et le publisher ajoute la page (ADR 0080).
  - **Traces** : historique `CHECK_OVERRIDDEN` avec `actor_id` ; journal `PUBLICATION_CHECK_OVERRIDDEN` avec `page_id`. Aucune notification.
- **`POST /publication-requests/{id}/pages/{page_id}/recheck`.** 202, `Idempotency-Key` acceptée, droits d'`authorize`. Page hors du document ou autre organisation : `404`.
  - **Refus** : `409 PUBLICATION_INVALID_TRANSITION` si la demande ou sa publication n'est pas `published`, ou avec `extensions.reason` : `future_pages_off`, `page_published`, `run_in_progress`, `page_not_blocked`.
  - **Effets** : une campagne limitée à la page est ouverte, et `PublicationPageRecheckRequested` part. Le handler `publication.on_page_recheck_requested` la remplit. Tout `passed` donne `PublicationPageReady` ; sinon `CHECK_FAILED` et la notification `publication_needs_correction`.
  - **Réponse** : `{ request_id, page_id, check_run_id, state: "checking" }`, avec `Location` vers la demande.
- **`GET /publications`, `GET /publications/{id}` et `/history`** viennent avec E12.1c1 (décrits plus bas) ; **`PATCH /publications/{id}`** vient avec E12.1c2 (décrit plus bas, ADR 0085). `suspend` et `resume` sont décrits plus bas (E12.1b).

**Précisions de la réalisation (E12.1a, ADR 0083).**

- **`POST /publications/{id}/withdraw`.** `Idempotency-Key` obligatoire (`428`). Droits `publication.withdraw` : auteur du document (`own`), archiviste et `org_admin` (`all`) ; tout autre appelant, ou une publication d'une autre organisation : `404` (INV-5).
  - **Corps** : `{ "reason" }`, 10 à 1000 caractères une fois les espaces retirés ; sinon `422 VALIDATION_ERROR` (champ `reason`). Champ inconnu refusé.
  - **Réponse** : `202`, `{ id, request_id, state: "withdrawn", ended_at }`. La suppression de la copie publique suit de façon asynchrone.
  - **Refus** : `409 PUBLICATION_INVALID_TRANSITION` (`extensions.from`, `extensions.to`) si la publication n'est ni `published` ni `suspended`.
  - **Effets, dans une transaction** : publication et demande passent à `withdrawn` avec `ended_at` ; `publication_history` `WITHDRAWN` avec le membre et `details.reason` ; journal `PUBLICATION_WITHDRAWN` ; évènement `PublicationWithdrawn`. Ensuite le publisher supprime la copie publique (portail, recherche, objets du bucket `public`, cache) et l'enregistrement OAI-PMH passe à `deleted`. La page archivée n'est pas touchée (INV-1).
  - **Journal** : `request_id`, `document_id`, `from_state`, `to_state`, `reason_length`. Jamais le texte du motif.
- **Expiration.** Pas d'endpoint : la tâche quotidienne `publication.expire_due` (00:15 UTC) fait passer à `expired` toute publication `published` dont `expires_at` est dépassé ; `public-api` la masque déjà dès `expires_at` (API-17). Journal `PUBLICATION_EXPIRED` (acteur `system:publication-expiry`, `expires_at`), historique `EXPIRED` sans acteur.
- **Route plateforme** : `/platform/publications/{id}/suspend|resume` (API-11) livrée en E13.5c (ADR 0095), voir §8.12.

**Précisions de la réalisation (E12.1b, ADR 0084).**

- **`POST /publications/{id}/suspend`.** `Idempotency-Key` obligatoire (`428`). Droit `publication.suspend` : `org_admin` de l'organisation ; tout autre appelant (auteur et archiviste compris) ou une autre organisation : `404` (INV-5).
  - **Corps** : `{ "reason" }`, 10 à 1000 caractères une fois les espaces retirés ; sinon `422 VALIDATION_ERROR`. Champ inconnu refusé.
  - **Réponse** : `202`, `{ id, request_id, state: "suspended", ended_at: null }`.
  - **Refus** : `409 PUBLICATION_INVALID_TRANSITION` (`extensions.from`, `extensions.to`) hors `published`.
- **`POST /publications/{id}/resume`.** Sans corps, mêmes droits, même idempotence. Réponse `202`, `{ id, request_id, state: "published", ended_at: null }`. Refus `409 PUBLICATION_INVALID_TRANSITION` hors `suspended`.
  - **Effets, dans une transaction** : publication et demande passent ensemble `published ⇄ suspended`, `ended_at` reste nul ; historique `SUSPENDED` (`details.reason`) ou `RESUMED` ; journal `PUBLICATION_SUSPENDED` (`reason_length` seulement) ou `PUBLICATION_RESUMED` ; évènement `PublicationSuspended` ou `PublicationResumed`.
  - **Asynchrone** : à la suspension, le publisher purge la zone publique (portail, recherche, bucket `public`, cache ; OAI-PMH `deleted`). À la reprise, il refait la copie enregistrée à l'identique, sans relancer les contrôles, puis les pages archivées pendant la suspension sont rattrapées (H-03).
  - **Pendant la suspension** : `404` public, sans mention de modération (API-17).

**Précisions de la réalisation (E12.1c1, ADR 0085).**

- **`GET /publications?document_id=&state=&cursor=&limit=`.** `{ items, next_cursor }`, tri `published_at` puis `id` décroissants. Chaque élément : `id`, `request_id`, `document_id`, `state`, `public_title`, `public_slug`, `published_at`, `ended_at`, `expires_at`, `public_url`. Seules les publications des documents lisibles sont renvoyées : filtre dans la requête SQL (INV-4) par `readable_document_ids`, permission `search.private`, ligne de matrice identique à `document.read` (H-21). `state` inconnu : `422 VALIDATION_ERROR` ; sans organisation active : `ORGANIZATION_REQUIRED` ; autre organisation : liste vide. L'archiviste et l'`org_admin` ont besoin du second facteur : `403 MFA_REQUIRED` sans lui.
- **`GET /publications/{id}`.** Le résumé ci-dessus plus `license`, `download_terms`, `include_future_pages` (lus sur la demande), `pages` (`page_id`, `number`, `is_full_page`, `published_at`, `withdrawn_at` ; toutes les pages, retirées comprises, sans pagination) et `can` (`update`, `withdraw`, `suspend`, `resume`). `public_url` = `{KIMOKO_PUBLIC_URL}/p/{org_slug}/{public_slug}`, seulement si `published` (`null` sinon, ou si l'URL du portail n'est pas configurée). `can.update` suit déjà la règle d'E12.1c2 (`publication.authorize`, état `published` ou `suspended`) (le `PATCH` est livré en E12.1c2). En-tête `ETag` : empreinte de l'id de la publication et de `publication_request.updated_at` (`app.publication` n'a pas de colonne `updated_at`, divergence avec API-03 consignée dans l'ADR 0085). Document non lisible ou autre organisation : `404`. Même exigence de second facteur que la liste.
- **`GET /publications/{id}/history?cursor=&limit=`.** `{ items, next_cursor }`, entrées `{ id, event, actor_id, occurred_at, details }` de cette publication seule, ordre chronologique (`occurred_at`, `id`, R17), pagination par curseur. La clé `details.reason` (motif d'un retrait ou d'une suspension) est retirée pour qui n'a pas `publication.authorize` sur le document ; ces lecteurs voient l'évènement sans motif.
**Précisions de la réalisation (E12.1c2, ADR 0085).**

- **`PATCH /publications/{id}`.** En-tête `If-Match` (l'`ETag` du détail) obligatoire : `428` sans, `412` si périmé. Corps `PublicationUpdateIn` : `expires_at` (date-heure future, ou `null` pour supprimer l'échéance), `download_terms`, `include_future_pages` ; tous facultatifs, au moins un (champs envoyés seulement). Champ inconnu ou `null` sur `download_terms` / `include_future_pages` : `422 VALIDATION_ERROR`, code `INVALID` ; corps vide : `422 VALIDATION_ERROR`, champ `body`, code `EMPTY` ; `expires_at` passé ou présent : `422 VALIDATION_ERROR`, champ `expires_at`, code `NOT_IN_THE_FUTURE` ; `download_terms` ∈ {`view_only`, `download_allowed`}. Une échéance déjà passée et non renvoyée est conservée. Si rien ne change (mêmes valeurs) : `200`, même `ETag`, aucune trace. Pour arrêter une publication tout de suite, utiliser le retrait.
  - **Réponse** : `200`, `PublicationOut` à jour, nouvel `ETag`.
  - **Droits** : `publication.authorize` sur le document (auteur, archiviste pour les fonds institutionnels, `org_admin`) ; sinon `404`.
  - **États** : `published` et `suspended` ; `409 PUBLICATION_INVALID_TRANSITION` (`extensions.from` et `extensions.to` = l'état) en `withdrawn` et `expired`. Ordre : `404`, `428`/`412`, `409`, `422`.
  - **Effets, dans une transaction** : demande et publication modifiées ensemble ; historique `UPDATED` (`details` : `{ <champ>: { "from", "to" } }` pour chaque champ modifié) ; journal `PUBLICATION_UPDATED` (`request_id`, `document_id`, `state`, `fields`, et `expires_at` si l'échéance a changé, jamais `download_terms`) ; évènement `PublicationUpdated` (`publication_id`, `request_id`, `document_id`, `future_pages_on`). L'`ETag` change (`publication_request.updated_at`).
  - **Asynchrone** : si la publication est `published`, le publisher met à jour la seule ligne publique (`expires_at`, `download_terms`, `updated_at`) et vide le cache, sans refaire de fichier (la date OAI-PMH ne bouge pas) ; si `include_future_pages` passe à vrai, les pages archivées sans publication sont rattrapées (H-03). Une publication `suspended` n'a rien dans la zone publique : la reprise refait la copie avec les nouvelles options.

**Précisions de la réalisation (E12.2b, ADR 0086).**

- **Droit** : `publication.report.handle`, l'`org_admin` seul, avec second facteur (`403 MFA_REQUIRED` sans lui).
- **`GET /publication-reports?state=open|handled&cursor=&limit=`.** `state` vaut `open` par défaut ; autre valeur : `422 VALIDATION_ERROR`. `{ items, next_cursor }`, les plus anciens d'abord (`created_at`, `id`), paginés par curseur. Chaque élément : `id`, `publication_id`, `page_number`, `reason`, `message` (tel que le visiteur l'a écrit, DB-13), `created_at`, `handled_at`, `handled_by`, `resolution`. **Le contact n'est jamais rendu.** Le droit est dans la requête (INV-4) : tout autre membre, ou une autre organisation, obtient une liste vide.
- **`POST /publication-reports/{id}/resolve`.** `Idempotency-Key` obligatoire (`428`). Corps `{ resolution, action }` : `resolution` de 10 à 1000 caractères après `strip` (`422 VALIDATION_ERROR`, champ `resolution`), `action` parmi `none`, `suspend`, `withdraw`. Tout autre appelant, ou un signalement inconnu : `404`. Déjà traité : `409 REPORT_ALREADY_HANDLED`. Dans une transaction : signalement traité (`handled_by`, `handled_at`, `resolution`), **contact effacé** (SEC-16), journal `PUBLICATION_REPORT_HANDLED` (`publication_id`, `reason`, `action`, `resolution_length` ; jamais le message, le contact ni la résolution) ; pour `suspend` ou `withdraw`, la publication change d'état comme par `POST /publications/{id}/suspend|withdraw`, la résolution servant de motif. Transition impossible : `409 PUBLICATION_INVALID_TRANSITION`, rien n'est écrit, le signalement reste ouvert. Réponse `200 { id, publication_id, action, handled_at, handled_by, publication_state }` (`publication_state` : `null` pour `none`).

`suspend` et `resume` sont aussi accessibles au `platform_operator` via `/platform/publications/{id}/suspend|resume` (contexte de plateforme, sans contenu privé) 🔷 API-11 ; précisions de la réalisation en §8.12 (E13.5c, ADR 0095).

### 8.10 Synchronisation hors connexion (P11)

| Méthode | Chemin | Permission | Idem. | Succès | Description |
|---|---|---|---|---|---|
| POST | `/sync/drafts` | `page.draft.write` | **O** | 200 | Lot d'opérations de brouillon — §9.11 |

### 8.11 Administration (organisation)

| Méthode | Chemin | Permission | Succès | Description |
|---|---|---|---|---|
| GET | `/audit?object_type=&object_id=&operation=&actor_id=&from=&to=` | `audit.read` (`org_admin`, `archivist`, ADR 0099) | 200 | Journal de l'organisation (curseur par `seq`) ; précisions ci-dessous |
| POST | `/audit:verify` | `org_admin` | 202 | Vérifie la chaîne de l'organisation ; rapport consultable |
| GET | `/audit/verifications/{id}` | `org_admin` | 200 | Rapport d'une vérification de la chaîne de l'organisation (E2.2b) |
| GET | `/admin/fixity-reports?from=&outcome=&limit=&cursor=` | `fixity.read` (`archivist`, `org_admin`) | 200 | Résultats d'intégrité (sans contenu) : `items` (`id`, `file_object_id`, `copy_location`, `checked_at`, `outcome`), du plus récent au plus ancien, curseur lié aux filtres (`400 INVALID_CURSOR` sinon) ; `coverage` : `window_days` (30), `archive_files`, et par copie `checked_files`, `failed_files`, `last_checked_at` ; la copie `primary` figure toujours. `outcome` : `ok`, `mismatch`, `missing`, `unreadable`, `error` (seul `ok` est un succès). Autre organisation : `404` (E13.2b, ADR 0092) |
| GET | `/admin/processing-register` | `org_admin` | 200 | Registre des traitements |
| PUT | `/admin/processing-register` | `org_admin` | 200 | Remplace tout le registre par différence : corps `{items}`, `If-Match` obligatoire (`428`, `412 VERSION_CONFLICT`), `422 VALIDATION_ERROR` ; `ETag` en réponse ; second facteur exigé (E13.5a, ADR 0096) |
| GET | `/admin/publication-policies` | `policy.manage` (`org_admin`) | 200 | Règles qui s'appliquent à l'organisation (globales fusionnées avec la dernière version de l'organisation) |
| PUT | `/admin/publication-policies/{code}` | `policy.manage` (`org_admin`) | 200 | Paramètres propres à l'organisation : crée une **nouvelle version** (idem. A) ; erreurs `POLICY_NOT_WEAKENABLE` 409, `VALIDATION_ERROR` 422, `VERSION_CONFLICT` 412 ; ne peut pas désactiver une règle globale bloquante 🔷 API-12 |
| GET | `/admin/quality-queue` | `archivist` | 200 | File de reprise : pages au score OCR faible |
| POST | `/admin/pages:rerun-ocr` | `archivist` | 202 | Relance la reconnaissance avec un autre moteur (`{ "page_ids", "engine" }`) |

Précisions de la réalisation (E13.1a, `GET /audit`, ADR 0099) : `org_admin` ou `archivist`, avec second facteur (`403 MFA_REQUIRED` sans lui) ; tout autre rôle de l'organisation : `403 FORBIDDEN_ACTION` ; autre organisation : `404`. Réponse `{ items, next_cursor }`, sans total, par `seq` décroissant ; `limit` 50 par défaut, 200 au plus. Chaque entrée : `id`, `seq`, `occurred_at`, `operation`, `object_type`, `object_id`, `actor_id`, `actor_role`, `actor_system`, `details` (identifiants, codes et états ; jamais de contenu ni de donnée personnelle). Filtres combinés par « et » ; `from` inclus, `to` exclu, avec fuseau. Une opération inconnue mais bien formée donne une liste vide ; un filtre mal formé : `422 VALIDATION_ERROR`. Le curseur est lié à l'organisation et aux filtres (`400 INVALID_CURSOR` sinon). La lecture n'est pas journalisée. `GET /documents/{id}/audit` (§8.2) n'est pas encore réalisé.

Précisions de la réalisation (E10.4b, paramétrage des règles par l'organisation, ADR 0065) : droit `policy.manage` (administrateur, second facteur) ; un autre rôle reçoit `403`, un code de règle inconnu `404`. Corps du `PUT` : `{ "parameters": {…}, "is_active"?: bool }` ; `parameters` **remplace** les précédents et n'accepte que ce que la règle lit (`privacy.pii` : `high_confidence`, `quality.legibility` : `min_quality_score`, nombres de 0 à 1 ; sinon `422 VALIDATION_ERROR`, champ `parameters.<clé>`, code `UNKNOWN_PARAMETER` ou `OUT_OF_RANGE`) ; `is_active` absent = inchangé. Pas de `severity` en entrée. `409 POLICY_NOT_WEAKENABLE` : désactiver une règle bloquante, ou activer une règle globale inactive (`consent.living_person_sheet`, phase 2). Chaque `PUT` crée la version suivante de la règle de l'organisation (les précédentes restent) ; deux versions écrites en même temps : `412 VERSION_CONFLICT`. Pas de `If-Match`. Réponse du `PUT` : une règle ; réponse du `GET` : `{ "items": [...] }`, une entrée par règle globale, avec `code`, `name`, `family`, `severity`, `rejects_definitively`, `is_active`, `parameters`, `source` (`global` ou `organization`), `version` (celle qui s'applique), `global_version`, `can_disable` (règle active et non bloquante). La règle effective n'est jamais plus faible que la globale (gravité la plus forte, rejet définitif si l'une des deux le demande). Journal `POLICY_UPDATED` : `code`, `version`, `scope = organization`, `is_active`, noms des paramètres ; jamais leurs valeurs.

### 8.12 Plateforme (sans contenu privé)

Contexte de plateforme : pas d'`X-Organization-Id` ; rôles `central_supervisor` ou `platform_operator`.

| Méthode | Chemin | Permission | Succès | Description |
|---|---|---|---|---|
| GET | `/platform/policies` | `central_supervisor` | 200 | Règles de contrôle globales |
| POST | `/platform/policies/{code}/versions` | `central_supervisor` | 201 | Nouvelle version d'une règle globale (`POLICY_UPDATED`) |
| GET | `/platform/anomalies?since=` | `central_supervisor` | 200 | Agrégats par organisation **sans contenu** (DB §15.3) |
| GET | `/platform/metrics` | `central_supervisor`, `platform_operator` | 200 | Critères du pilote (pages archivées, utilisateurs actifs) |
| GET | `/platform/organizations` | `platform_operator` | 200 | Annuaire (nom, slug, pays) |
| POST | `/platform/organizations` | `platform_operator` | 201 | Crée une organisation et son premier `org_admin` (invitation) |
| GET | `/platform/publications?org=&slug=` | `platform_operator` | 200 | Trouve une publication en vigueur par les slugs de son adresse publique : `{ id, org, slug, state }` (E13.5c) |
| POST | `/platform/publications/{id}/suspend` · `/resume` | `platform_operator` | 202 | Modération ; la réponse ne contient que des métadonnées publiques |
| POST | `/platform/audit:verify` | `platform_operator` | 202 | Vérification de la chaîne `platform` |
| GET | `/platform/audit/verifications/{id}` | `platform_operator` | 200 | Rapport d'une vérification de la chaîne `platform` (E2.2b) |

Précisions de la réalisation (E13.5c, ADR 0095) — modération par l'exploitant :

- **Droit** : `publication.suspend`, `platform_operator` seul, second facteur exigé (`403 MFA_REQUIRED`) ; tout autre rôle, `org_admin` et `central_supervisor` compris : `403` ; `X-Organization-Id` : `422`.
- **`GET /platform/publications?org=&slug=`.** `org` : slug de l'organisation, `slug` : slug public de la publication (ceux de l'adresse du portail). Réponse `200 { id, org, slug, state }`, `state` ∈ {`published`, `suspended`}. Inconnue, ou publication ni `published` ni `suspended` : `404`.
- **`POST /platform/publications/{id}/suspend`** (corps `{ reason }`, 10 à 1000 caractères après `strip`, `422 VALIDATION_ERROR` sinon) **et `/resume`** (sans corps). `Idempotency-Key` obligatoire (`428`). Réponse `202 { id, request_id, state, ended_at: null }`, sans `document_id` ni titre. Inconnue ou ni `published` ni `suspended` : `404` ; suspension hors `published` ou reprise hors `suspended` : `409 PUBLICATION_INVALID_TRANSITION`.
- **Effets** : ceux de `POST /publications/{id}/suspend|resume` (historique `SUSPENDED` avec `details.reason` ou `RESUMED`, l'exploitant comme acteur ; évènement `PublicationSuspended` ou `PublicationResumed` ; le publisher purge puis refait la copie), dans une transaction de l'organisation qui ne touche que la demande et la publication. Journal `PUBLICATION_SUSPENDED` ou `PUBLICATION_RESUMED` dans la chaîne de l'organisation, rôle `platform_operator`, `details.via = "platform"`, `reason_length` (jamais le motif).

Précisions (E2.2b, décision du 04/12/2026 : rapport consultable = ressource dédiée `audit_verification`, `DATABASE_DESIGN.md` §13.1) :

- `POST /audit:verify` (contexte d'organisation) et `POST /platform/audit:verify` (contexte de plateforme) exigent `audit.verify` exercée **avec** second facteur (`403 MFA_REQUIRED` sinon, `403 FORBIDDEN_ACTION` sans la permission) sur la chaîne **du contexte** : celle de l'organisation active pour `org_admin`, la chaîne `platform` pour `platform_operator`. Pas de corps. Réponse `202` : le rapport (`state = "pending"`) et `Location: /api/v1/audit/verifications/{id}` (ou `/api/v1/platform/audit/verifications/{id}`). Le rapport et l'événement `AuditVerificationRequested` sont écrits dans la même transaction ; le worker (`admin.on_audit_verification_requested`, file `default`) recalcule la chaîne et termine le rapport avec l'entrée `AUDIT_CHAIN_VERIFIED` (`details.verification_id`), une seule fois même si le job est rejoué. La demande elle-même n'a pas d'opération au catalogue : le demandeur est conservé dans le rapport (`requested_by`). `Idempotency-Key` acceptée (§5.1, E2.5) : rejouée, elle renvoie le même rapport et le même `Location` sans nouvelle vérification.
- `GET …/verifications/{id}` : même permission vérifiée d'abord (un membre sans elle reçoit `403`, quel que soit l'identifiant), puis rapport de la chaîne du contexte seulement : inconnu, d'une autre organisation ou de l'autre chaîne → `404`.
- Corps d'un rapport : `id`, `chain` (`organization` \| `platform`), `kind` (`scheduled` : tâche quotidienne `audit.verify_chain` ; `on_demand`), `state` (`pending` \| `completed`), `requested_by`, `requested_at`, `completed_at`, `result` (`valid` \| `broken`, `null` tant que `pending`), `entries_checked`, `last_seq`, `broken_seq` et `reason` (`seq_gap` \| `prev_hash_mismatch` \| `entry_hash_mismatch`) si `broken`. Aucun contenu de journal.
- Contexte de plateforme (premières routes `/platform/*`) : `X-Organization-Id` présent → `422 VALIDATION_ERROR` (champ `X-Organization-Id`, code `NOT_ALLOWED`) ; rôles de plateforme lus en base (`platform_role`) ; sans rôle de plateforme, aucune permission (`403`).

Précisions (E13.5b, ADR 0094) :

- `GET /platform/anomalies?since=` : `audit.read`, grant `aggregate`, donc `central_supervisor` seul (`platform_operator` : `403`) ; `GET /platform/metrics` : `platform.metrics.read`, les deux rôles de plateforme. Second facteur exigé (`403 MFA_REQUIRED`) ; rôle d'organisation, même `org_admin` : `403 FORBIDDEN_ACTION`.
- `since` : date ISO 8601 avec fuseau ; défaut 30 jours ; dans le futur, sans fuseau ou à plus d'un an : `422 VALIDATION_ERROR` (champ `since`).
- Réponse de `anomalies` : `{ "since", "items": [{ "organization_id", "slug", "name", "is_canary", "checks_failed", "checks_uncertain", "reports_open", "fixity_failures" }] }` ; réponse de `metrics` : `{ "items": [{ "organization_id", "slug", "name", "is_canary", "archived_pages", "active_members" }] }`. `active_members` : adhésions non révoquées de comptes non désactivés. Une entrée par organisation, organisation canari comprise (`is_canary: true`, ADR 0082). Jamais d'identifiant de document, de page, de bloc ou de fichier, jamais de texte. Pas de journal (lecture).

---

## 9. API privée — contrats détaillés des actions critiques

Les exemples sont normatifs pour la **forme** ; les valeurs sont illustratives.

### 9.1 `POST /api/v1/pages/{id}/archive:preview`

Aucune écriture métier. Réponse `200` même si des contrôles échouent (le résultat est une information) :

```json
{
  "page_id": "0193…",
  "next_number": 12,
  "checks": [
    { "code": "title_present", "outcome": "passed" },
    { "code": "date_or_undated", "outcome": "passed" },
    { "code": "author_present", "outcome": "passed" },
    { "code": "source_or_unsourced_accepted", "outcome": "failed",
      "message": "2 blocs n'ont pas de source. Ajoutez une source ou acceptez « Non sourcé ».",
      "block_ids": ["0193…", "0193…"] },
    { "code": "rights_and_consents", "outcome": "passed" },
    { "code": "files_clean", "outcome": "passed" },
    { "code": "at_least_one_block", "outcome": "passed" },
    { "code": "pdfa_valid", "outcome": "passed" }
  ],
  "can_archive": false,
  "preview": { "pdf_url": "https://…(présignée 10 min)", "sha256": "…", "page_count": 1 },
  "archive_token": null,
  "token_expires_at": null,
  "warning_text": "Cette page deviendra définitive : elle ne pourra plus être modifiée ni supprimée."
}
```

- `archive_token` n'est émis que si `can_archive = true` : jeton signé (HMAC, `core.security`) contenant `page_id`, `user_id`, `draft_hash`, `preview_sha256`, `exp` (15 minutes).
- L'aperçu est **exactement** la représentation archivable qui sera scellée (R5).
- Le rendu est synchrone (< 2 s visé) ; au-delà de 10 s → `503 PREVIEW_TIMEOUT` avec `Retry-After`.

Précisions de la réalisation (E5.3) :

- `checks` compte huit contrôles : les sept de `prechecks` puis `pdfa_valid`. La représentation n'est produite que si `files_clean` et `at_least_one_block` sont `passed` ; sinon `pdfa_valid` vaut `skipped` (jamais un succès, INV-11), `preview` est `null`. Un rendu refusé par PDF/A donne `failed`, un outil en panne `error`.
- `preview.pdf_url` est un lien relatif de **10 minutes** (`/api/v1/files/content/{token}`) ; le fichier est chiffré dans `working` (rôle `archival_rendition`) et sa lecture est journalisée (`FILE_ACCESSED`). `page_count` est compté par le moteur de rendu.
- Jeton : HS256 (`ACTION_TOKEN_HMAC_KEY_FILE`, rotatif), `purpose=archive`, `org`, `uid`, `page_id`, `draft_hash`, `preview_sha256`, `preview_file_id`, `iat`, `exp`. `draft_hash` couvre les métadonnées, les blocs (texte, empreinte de fichier, légende, langue, sensibilité, sources) et les consentements applicables avec leur validité du jour ; il n'est pas écrit dans `page.draft_hash` avant l'archivage.
- Droits : `404` si le brouillon n'est pas visible, `403` sans `page.archive`, `409 PAGE_SEALED` / `DOCUMENT_SEALED`, `413 PAGE_TOO_LARGE` au-delà de `ARCHIVE_MAX_PAGE_BYTES`. Pas de `Idempotency-Key` (aucune écriture métier) ; l'aperçu n'est pas journalisé ; limiteur de 30 / minute à venir.
- Un aperçu jamais confirmé laisse un fichier orphelin dans `working`, balayé en E5.7.

### 9.2 `POST /api/v1/pages/{id}/archive`

```json
// Requête — Idempotency-Key obligatoire
{ "archive_token": "eyJ…", "confirm": true }
```

```json
// Réponse 200
{
  "page_id": "0193…", "state": "archived", "number": 12,
  "seal": { "sealed_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
            "sealed_hash_short": "9f86d081", "archived_at": "2026-11-23T10:14:03.512345Z",
            "archived_by": { "id": "…", "display_name": "…", "orcid": null }, "manifest_version": 1 },
  "citation": { "text": "Mouyondzi, page 12, archivée le 23/11/2026", "public_identifier": null },
  "document_state": "archived"
}
```

| Erreur | Statut | Quand |
|---|---|---|
| `ARCHIVE_TOKEN_INVALID` | 409 | Signature invalide, expiré, autre page ou autre utilisateur |
| `ARCHIVE_TOKEN_STALE` | 409 | Le brouillon a changé depuis l'aperçu (refaire l'aperçu) |
| `PAGE_SEALED` | 409 | Déjà archivée — **avec la même `Idempotency-Key`, la réponse 200 initiale est renvoyée** |
| `DOCUMENT_SEALED` | 409 | Document scellé entre-temps |
| `ARCHIVE_CONFIRMATION_REQUIRED` | 422 | `confirm` absent ou faux |

Les traitements consécutifs (texte reconnu, dérivés, indexation, pages futures) sont asynchrones ; l'état du texte reconnu apparaît dans `GET /pages/{id}` (`recognized_text.status`).

Précisions de la réalisation (E5.4c) :

- Une seule transaction : le document puis la page sont verrouillés (même ordre que les modifications, E4.3), le brouillon est relu, le jeton vérifié, les contrôles rejoués, la page scellée (`PageSealer`), `PAGE_ARCHIVED` journalisé (`PAGE_ERRATUM_ADDED` en plus pour un erratum) et l'événement `PageArchived` (identifiants seulement : `page_id`, `document_id`, `number`, `sealed_hash`) écrit dans l'outbox. La réponse idempotente est enregistrée dans la même transaction.
- Ordre des refus : `confirm` absent ou faux → `422 ARCHIVE_CONFIRMATION_REQUIRED` ; brouillon non visible → `404` ; sans `page.archive` → `403` ; `DOCUMENT_SEALED` / `PAGE_SEALED` ; puis le jeton.
- `ARCHIVE_TOKEN_INVALID` couvre aussi un `preview_file_id` qui n'est pas la représentation `archival_rendition`, saine, de cette page dans `working`, ou dont l'empreinte n'est pas `preview_sha256` : ce qui est scellé est exactement l'aperçu montré (R5).
- `ARCHIVE_TOKEN_STALE` : le `draft_hash` recalculé sous verrou diffère de celui du jeton.
- `422 ARCHIVE_PRECHECK_FAILED` (extension `checks` : codes des contrôles non `passed`) si un des sept contrôles échoue au rejeu (par exemple consentement révoqué depuis l'aperçu) : seul `passed` est un succès (INV-11). Le contrôle PDF/A est établi par le jeton.
- `citation.text` est traduit (`archiving.citation`) ; `public_identifier` reste `null` tant que la page n'est pas publiée (H-18). `document_state` est l'état du document après la page (R8). Les copies de `working` restent jusqu'à E5.7.

### 9.3 `POST /api/v1/documents/{id}/pages:archive` (archivage groupé, H-07)

```json
// Requête — Idempotency-Key obligatoire ; au plus 50 éléments 🔷 API-13
{ "items": [ { "page_id": "…", "archive_token": "…" }, { "page_id": "…", "archive_token": "…" } ], "confirm": true }
```

```json
// Réponse 200 — une transaction par page, dans l'ordre ; arrêt au premier échec
{
  "results": [
    { "page_id": "…", "outcome": "archived", "number": 12, "sealed_hash": "…" },
    { "page_id": "…", "outcome": "failed", "error": { "code": "ARCHIVE_TOKEN_STALE", "title": "…" } },
    { "page_id": "…", "outcome": "not_attempted" }
  ]
}
```

Les pages doivent être données dans l'ordre d'affichage des brouillons ; sinon `422 BULK_ORDER_INVALID`.

Précisions de la réalisation (E5.6, ADR 0036) :

- Refus du lot entier, avant tout archivage : `422 ARCHIVE_CONFIRMATION_REQUIRED`, `422 VALIDATION_ERROR` (aucun élément ou plus de 50), `404` (document ou page inaccessible, page d'un autre document), `403 FORBIDDEN_ACTION` (droit `page.archive` absent, ou `archiving.allow_bulk_archive` désactivé), `409 DOCUMENT_SEALED`, `422 BULK_ORDER_INVALID`.
- La sélection peut sauter des brouillons, sans les intervertir ni répéter une page.
- Chaque page suit les règles du §9.2 ; son éventuel échec donne `error.code` et `error.title`. Les champs sans objet sont absents de la réponse.
- Un lot interrompu se renvoie tel quel : une page déjà scellée par la même personne à partir de l'aperçu de son jeton (encore valide) est rapportée `archived`.

### 9.4 `POST /api/v1/pages/{id}/errata`

```json
// Requête
{ "title": "Erratum — page 12" }
// Réponse 201 : la page brouillon créée (§7.2), avec "corrects_page": { "id": "…", "number": 12 }
```

Précisions de la réalisation (E8.2) :
- Droit : `page.draft.write` sur le document. Cela couvre l'auteur et l'invité, qui prépare (H-08) ; seul l'auteur archive.
- `Idempotency-Key` est acceptée.
- Le corps peut être `{}`. Un titre absent ou vide prend « Erratum — page n » dans la langue de la requête (clé `documents.erratum.default_title`).
- Ordre des contrôles : `404` (page illisible, d'une autre organisation ou brouillon d'autrui), `403` (`FORBIDDEN_ACTION`), `409 DOCUMENT_SEALED` (DOM-09), puis `422 ERRATUM_TARGET_INVALID` si la page n'est pas `archived` (brouillon, erratum en construction, page retirée).
- L'erratum est créé en construction à la fin du document. Il est journalisé `PAGE_CREATED`, avec `corrects_page_id` ; `PAGE_ERRATUM_ADDED` est écrit à son archivage (§9.2).
- Le détail d'une page porte :
  - `corrects_page` (`id`, `number`) pour un erratum ;
  - `errata`, les errata **archivés** seulement, par numéro, lus dans `v_page_errata`. Ils sont visibles de tout lecteur de la page corrigée ; un erratum en construction n'y apparaît jamais, pour personne (INV-4, INV-9). La liste est toujours vide pour un brouillon.
- `can.create_erratum` est vrai pour une page `archived` d'un document non scellé, si la personne a `page.draft.write`.
- `corrects_page_id` reste dans la représentation d'une page (§7.2, listes comprises).

### 9.5 `POST /api/v1/documents/{id}/seal`

```json
// Requête — Idempotency-Key obligatoire
{ "confirmation": "SCELLER mouyondzi" }
```

```json
// 200
{ "id": "…", "state": "sealed", "sealed_at": "…", "sealed_by": { "id": "…", "display_name": "…" }, "page_count": 143 }
```

```json
// 409 si des brouillons restent
{ "type": "…/problems/draft-pages-remain", "title": "Des pages sont encore en construction", "status": 409,
  "code": "DRAFT_PAGES_REMAIN", "detail": "Archivez ou supprimez les pages en construction avant de sceller.",
  "draft_page_ids": ["…", "…"] }
```

| Erreur | Statut |
|---|---|
| `SEAL_CONFIRMATION_INVALID` (texte différent de « SCELLER » + slug) | 422 |
| `DRAFT_PAGES_REMAIN` | 409 |
| `IMPORT_IN_PROGRESS` (un import du document n'est pas terminé, ADR 0052) | 409 |
| `NO_ARCHIVED_PAGE` (DOM-06) | 409 |
| `DOCUMENT_SEALED` | 409 (ou réponse initiale avec la même clé) |

Le texte de confirmation affiché par la PWA rappelle qu'**aucune page, y compris un erratum, ne pourra plus être ajoutée** (DOM-09).

Précisions de la réalisation (E8.1 ; ADR 0052) : réservé à `document.seal` (auteur ; `org_admin` d'un fonds institutionnel), `Idempotency-Key` obligatoire (`428`). Ordre des contrôles, après `404` (document illisible), `403` (`FORBIDDEN_ACTION`) et `409 DOCUMENT_SEALED` : confirmation (`422`, champ `confirmation`), import en cours (`409 IMPORT_IN_PROGRESS`), brouillons (`409 DRAFT_PAGES_REMAIN`, `draft_page_ids` ne nomme que les brouillons que l'appelant peut lire, INV-9), aucune page archivée (`409 NO_ARCHIVED_PAGE`). Une page `withdrawn` compte comme archivée (R8). Le détail du document porte `can.seal` (document `archived` et droit `document.seal`). Journal `DOCUMENT_SEALED` (`page_count`), évènement `DocumentSealed`. La base refuse les mêmes cas (`trg_a_document_sealed`).

### 9.6 `POST /api/v1/publication-requests`

```json
// Requête
{
  "document_id": "0193…",
  "scope": [
    { "type": "document" },
    { "type": "page", "page_id": "0193…", "excluded": true },
    { "type": "block", "block_id": "0193…", "excluded": true }
  ],
  "include_future_pages": true,
  "public_title": "Mouyondzi — mémoire du village",
  "public_description": "…",
  "license": "CC-BY-NC-4.0",
  "download_terms": "view_only",
  "expires_at": null
}
```

```json
// Réponse 201
{
  "id": "0193…", "state": "draft",
  "resolved_scope": {
    "pages": [
      { "page_id": "…", "number": 1, "blocks": "all" },
      { "page_id": "…", "number": 2, "blocks": ["…", "…"] }
    ],
    "excluded_pages": [3],
    "future_pages_included": true
  },
  "warnings": [
    { "code": "UNSOURCED_BLOCKS", "count": 4 },
    { "code": "SENSITIVE_BLOCKS_EXCLUDED_BY_DEFAULT", "count": 1 }
  ]
}
```

Règles :
- Chaque `page_id` / `block_id` appartient au document et à une page `archived` ; sinon `422 SCOPE_NOT_ARCHIVED` (avec la liste).
- Un périmètre `document` résout toutes les pages archivées actuelles (et futures si `include_future_pages`).
- Les blocs `sacred` et `restricted` sont **toujours** exclus de la résolution et signalés ; les inclure explicitement → `422 SACRED_NOT_PUBLISHABLE` 🔷 API-14.
- `warnings` n'empêche rien ; les contrôles bloquants ont lieu après autorisation.

Précisions de la réalisation (E10.2b ; ADR 0058, 0059) :
- Seul l'**auteur du document** demande (`publication.request`) : tout autre appelant (archiviste, administrateur, autre auteur, autre organisation) reçoit `404`. `Idempotency-Key` acceptée, non obligatoire, sur `POST /publication-requests`, `…/submit` et `…/cancel`.
- La réponse de `POST`, `GET`, `PATCH`, `submit` et `cancel` porte aussi `scope` (le périmètre demandé), les options, `requested_at`, `updated_at`, `scope_error` et `can {update, submit, cancel}` (API-04) ; `ETag` sur chaque réponse. `resolved_scope.excluded_pages` liste les numéros des pages archivées non couvertes ; `blocks` vaut `"all"` quand tous les blocs de la page sont retenus, sinon la liste de leurs identifiants.
- `GET /publication-requests/{id}` recalcule le périmètre à chaque lecture. Si une page a été retirée depuis, la réponse reste `200` avec `resolved_scope: null`, `warnings: []` et `scope_error: {code}` ; `submit` répond alors `422 SCOPE_NOT_ARCHIVED`. Après `cancel`, `resolved_scope` vaut `null`. La dernière campagne de contrôles et ses résultats viendront avec `authorize` (E10.3).
- `PATCH` : champs envoyés seulement ; `scope` remplace tout le périmètre ; `null` efface `public_description`, `license` et `expires_at` (`null` refusé pour `public_title`, `download_terms`, `include_future_pages` et `scope`). `428` sans `If-Match`, `412 VERSION_CONFLICT` si la version a changé (contrôle sous verrou), `409 PUBLICATION_INVALID_TRANSITION` hors `draft`.
- `GET /publication-requests` : les demandes sur les documents dont l'appelant est l'auteur (droit dans la requête, INV-4), les plus récentes d'abord, pagination par curseur lié à ses filtres (`document_id`, `state`). Un document qui n'est pas le sien donne une liste vide, non un `404`.

### 9.7 `POST /api/v1/publication-requests/{id}/authorize`

```json
// Requête — Idempotency-Key obligatoire
{ "declaration_version": "2026-11", "declaration_accepted": true }
```

```json
// Réponse 202 — Location: /api/v1/publication-requests/{id}
{ "id": "…", "state": "checking", "check_run_id": "…" }
```

| Erreur | Statut |
|---|---|
| `DECLARATION_REQUIRED` (`declaration_accepted` faux, ou version différente de celle en vigueur) | 422 |
| `RIGHTS_REQUIRED` (licence ou droits de diffusion absents) | 422 |
| `PUBLICATION_INVALID_TRANSITION` | 409 |

Résultat des contrôles (dans `GET /publication-requests/{id}`) :

```json
{
  "id": "…", "state": "needs_correction",
  "last_check_run": {
    "id": "…", "started_at": "…", "finished_at": "…", "engine_version": "1.0.0",
    "ready": false,
    "results": [
      { "id": "…", "policy_code": "integrity.hash", "policy_version": 1, "severity": "blocking",
        "target": { "type": "page", "number": 12 }, "outcome": "passed" },
      { "id": "…", "policy_code": "privacy.pii", "policy_version": 1, "severity": "blocking",
        "target": { "type": "block", "page_number": 14, "block_position": 2 }, "outcome": "uncertain",
        "details": { "entity_types": ["PHONE_NUMBER"], "confidence": 0.62 },
        "overridable": true, "overridden_by": null }
    ]
  }
}
```

`details` ne contient **jamais** l'extrait détecté (DB-17) ; l'interface renvoie l'utilisateur vers le bloc concerné.

Précisions de la réalisation (E10.3b ; ADR 0061) :
- `authorize` : `Idempotency-Key` obligatoire (`428`). Droit `publication.authorize` : l'auteur du document, l'archiviste d'un fonds institutionnel, l'administrateur d'organisation (second facteur selon le rôle, `403 MFA_REQUIRED`) ; tout autre appelant reçoit `404`. Ordre des erreurs, après `404` et `403` : `409 PUBLICATION_INVALID_TRANSITION`, `422 DECLARATION_REQUIRED`, `422 RIGHTS_REQUIRED` (licence absente, champ `license`). Effet, dans une transaction : déclaration conservée avec la personne et son rôle, `awaiting_authorization → authorized → checking`, campagne ouverte (`check_run_id`), journal `PUBLICATION_AUTHORIZED`, évènement `PublicationAuthorized`. Les contrôles s'exécutent ensuite dans un handler (`publication.on_authorized`) : la demande passe à `ready`, `needs_correction` ou `rejected` (INV-11 : tant que les règles à outils manquent, elle reste `needs_correction`).
- `POST /publication-requests/{id}/recheck` : 202, `Idempotency-Key` acceptée, mêmes droits ; `needs_correction → checking`, nouvelle campagne (les précédentes sont conservées), évènement `PublicationRecheckRequested`, même réponse que `authorize`. `409 PUBLICATION_INVALID_TRANSITION` hors `needs_correction`.
- `GET /publication-requests/{id}` : lisible aussi par qui peut autoriser. `last_check_run` donne la dernière campagne (`finished_at` nul tant qu'elle court, `ready`) ; `target` vaut `{type: request}`, `{type: page, number}` ou `{type: block, page_number, block_position}` ; `overridable` vaut vrai pour un `uncertain` bloquant non levé (la levée est E10.4). `can` porte aussi `authorize` et `recheck`. Depuis E11.7c (ADR 0081), le champ optionnel `future_pages` donne, pour chaque page future qui a une campagne : `page_id`, `number`, `state` (`checking`, `blocked`, `ready`, `published`), `last_check_run` (même format) et `can_recheck`.

### 9.8 `POST /api/v1/imports/{id}/accept`

```json
// Requête — Idempotency-Key obligatoire
{ "unsourced_accepted": true }
// Réponse 202 — Location: /api/v1/imports/{id}
{ "id": "…", "state": "accepting", "pages_to_archive": 48 }
```

L'état de la réponse est `accepting` : `accepted` n'est atteint qu'après la dernière page (ADR 0047, 0051). L'archivage des pages se poursuit de façon asynchrone, page par page, dans l'ordre ; `GET /imports/{id}` expose `archived_pages` / `page_count`. Erreurs : `IMPORT_PAGES_NOT_REVIEWED` (422, avec la liste des index dans `pages`), `CONSENT_REQUIRED` (422, index dans `pages`), `IMPORT_NOT_REVIEWABLE` (409).

🔷 **API-15** — L'acceptation est asynchrone (`202`) parce qu'un import peut compter des centaines de pages ; chaque page reste archivée dans sa propre transaction, et un échec arrête la suite (l'import passe en `failed` avec `error_code`, les pages déjà archivées le restent).

### 9.9 Téléversement

```json
// POST /api/v1/uploads — Idempotency-Key obligatoire
{ "filename": "marche-1958.tif", "media_type": "image/tiff", "size_bytes": 48211331,
  "sha256": "…", "purpose": "block_file" }
// 201
{ "upload_id": "…", "part_size": 5242880,
  "parts": [ { "part_number": 1, "url": "https://…" }, { "part_number": 2, "url": "https://…" } ],
  "expires_at": "…" }

// POST /api/v1/uploads/{id}/parts:refresh — sans corps ; 200, même forme que la création mais
// seulement avec les parts que le stockage ne détient pas encore (reprise, API-09)

// POST /api/v1/uploads/{id}/complete — sans corps (E3.3b) : le serveur lit la liste des parts
// auprès du stockage et ne croit pas celle du navigateur ; Location: /api/v1/uploads/{id}
// 202
{ "upload_id": "…", "scan_state": "pending", "file_id": null, "media_type": "image/tiff" }

// GET /api/v1/uploads/{id}
{ "upload_id": "…", "scan_state": "clean", "file_id": "…", "media_type": "image/tiff" }
```

Précisions de la réalisation (E3.3b) : `parts` liste toutes les parts de 1 à N ; les URL valent 15 minutes (`expires_at`) et le téléversement peut être repris pendant 24 heures (`upload_expires_at`, H-24) ; `complete` répond `422 UPLOAD_INCOMPLETE` si une part manque ou si la somme des tailles diffère de l'annonce, `409 UPLOAD_EXPIRED` après l'échéance, et se rejoue sans effet (un seul `UploadCompleted`) ; `scan_state` reste `pending` jusqu'à la vérification (E3.3c) : la tâche `ingestion.verify_upload` contrôle taille, empreinte (`hash_mismatch` si fausse), type réel par *magic bytes* et limites des ZIP (`rejected_type` pour un type interdit ou falsifié, SVG, HEIC, archive dangereuse), réécrit le fichier chiffré et passe à `scanning` (l'antivirus conclut en E3.4) ; un fichier refusé n'est conservé nulle part. Un membre qui n'a que le rôle d'invité de document ne peut pas annoncer de téléversement tant que `documents` (E4) ne vérifie pas une invitation réelle. Un téléversement n'est visible que de son créateur (`404` sinon).

Limites par défaut (paramétrables) : image 200 Mio, PDF 500 Mio, audio 200 Mio, document bureautique 100 Mio ; au-delà `422 FILE_TOO_LARGE`. Types autorisés : listés dans `SECURITY_MODEL.md`. Le type **réel** (magic bytes) fait foi ; une empreinte différente de l'annonce donne `scan_state = hash_mismatch`.

### 9.10 `GET /api/v1/search`

```json
{
  "items": [{
    "page_id": "0193…",
    "document": { "id": "…", "title": "Mouyondzi" },
    "page_number": 12, "page_state": "archived", "page_title": "Le marché de 1958",
    "snippet": "… le <mark>marché</mark> se tenait chaque samedi …",
    "highlights": [ { "block_id": "…", "word_start": 118, "word_end": 119 } ],
    "score": 0.83,
    "citation": { "text": "Mouyondzi, page 12, archivée le 23/11/2026", "public_identifier": null }
  }],
  "next_cursor": null,
  "total_estimate": 37
}
```

- `snippet` est du HTML **assaini** ne contenant que `<mark>`.
- `state=draft` ne renvoie que les brouillons de l'utilisateur (et des documents où il est invité) ; `page_number` est alors `null`.
- Résultats, `total_estimate` et `highlights` sont calculés **dans la requête filtrée par les droits** (INV-4).

Précisions de la réalisation (E9.2, ADR 0054, 0055) : `q` obligatoire, 1 à 200 caractères après suppression des blancs (`422` sur `q` sinon) ; `limit` de 1 à 100 (défaut 50) ; `state` vaut `archived` par défaut, `draft` ou `all` ajoutent les brouillons de l'appelant ; `type` filtre sur le type du bloc (`text`, `image`, `pdf`, `audio`) ; `from` et `to` gardent les pages dont la période chevauche l'intervalle (`from` postérieur à `to` : `422` sur `from`). `snippet` ne contient que `<mark>` (le reste est échappé). `highlights` : plages de mots du texte du bloc, fin exclue, au plus 50 par résultat. `citation` est `null` pour un brouillon. Une page est classée par `ts_rank_cd`, plus 0,5 si son titre correspond aussi ; le titre seul ne suffit pas à trouver une page. Le curseur est lié à l'organisation, à l'appelant, à `q` et aux filtres (`400 INVALID_CURSOR` sinon). Un archiviste ou un administrateur sans second facteur reçoit `403 MFA_REQUIRED` (SEC-01) ; un visiteur reçoit `200` sans résultat. Aucune entrée de journal d'audit ; `q` n'est jamais journalisé (DEP-10, SEC-06).

### 9.11 `POST /api/v1/sync/drafts`

```json
// Requête — Idempotency-Key obligatoire (identifiant du lot)
{
  "operations": [
    { "op_id": "0193…", "type": "create_document", "client_id": "0193…",
      "payload": { "title": "Collecte du 12/11", "description": null } },
    { "op_id": "0193…", "type": "create_page", "client_id": "0193…", "document_id": "0193…",
      "payload": { "title": "Le marché", "date": { "start": "2026-11-12", "precision": "day" } } },
    { "op_id": "0193…", "type": "create_block", "client_id": "0193…", "page_id": "0193…",
      "payload": { "type": "image", "file_id": "0193…", "caption": "…" } },
    { "op_id": "0193…", "type": "update_block", "client_id": "0193…", "base_version": "\"e3b0…\"",
      "payload": { "text_content": { } } }
  ]
}
```

```json
// Réponse 200
{
  "results": [
    { "op_id": "…", "outcome": "applied", "server_id": "0193…", "version": "\"a1b2…\"" },
    { "op_id": "…", "outcome": "applied", "server_id": "0193…", "version": "\"c3d4…\"" },
    { "op_id": "…", "outcome": "conflict", "server_version": "\"f5e6…\"", "server_state": { } },
    { "op_id": "…", "outcome": "rejected", "error": { "code": "PAGE_SEALED" } }
  ]
}
```

Règles :
- Types d'opérations : `create_document` 🔷 API-16, `update_document`, `create_page`, `update_page`, `delete_page`, `create_block`, `update_block`, `delete_block`, `reorder_pages`, `link_source`, `unlink_source`.
- **Aucune** opération irréversible : `archive`, `seal`, `publish`, `withdraw` → `rejected` avec `OFFLINE_IRREVERSIBLE_FORBIDDEN` (DOM-15).
- Les identifiants sont générés côté client (UUIDv7) ; `client_id` devient l'`id` serveur s'il est libre (sinon conflit).
- Chaque `op_id` est idempotent individuellement (rejouer un lot partiellement appliqué ne crée pas de doublon).
- Opérations appliquées dans l'ordre ; une opération dont dépend une opération rejetée est `rejected` (`DEPENDENCY_FAILED`).
- Conflit : la version serveur l'emporte ; la PWA conserve la version locale comme **copie de brouillon** (DOMAIN_MODEL §9.22).
- Au plus 200 opérations par lot.

### 9.12 `POST /api/v1/blocks/{id}/trust`

```json
// Requête
{ "status": "interpretation", "validation_level": null, "reason": "Le témoignage n'est pas corroboré." }
// Réponse 200
{ "block_id": "…", "trust": { "status": "interpretation", "origin": "human", "validation_level": "proposed",
  "validated_by": null, "validated_at": null }, "status_change_ids": ["…"] }
```

`reason` obligatoire (≥ 3 caractères). Au moins un des deux champs `status` / `validation_level` non nul. L'origine n'est jamais modifiable par l'API.

### 9.13 Retrait exceptionnel

```json
// POST /api/v1/pages/{id}/withdrawal-requests
{ "reason_code": "personal_data", "reason_text": "Demande de la personne concernée du 20/11/2026.",
  "public_notice": "Page retirée le JJ/MM/AAAA — motif : données personnelles.", "crypto_shred": false }
// 201
{ "id": "…", "page_id": "…", "state": "awaiting_approvals",
  "approvals": { "org_admin": null, "archivist": null } }

// POST /api/v1/withdrawal-requests/{id}/approve — Idempotency-Key obligatoire
// 200 (seconde approbation)
{ "id": "…", "state": "executed", "executed_at": "…",
  "approvals": { "org_admin": { "id": "…", "at": "…" }, "archivist": { "id": "…", "at": "…" } } }
```

`WITHDRAWAL_APPROVAL_INVALID` : approbateur sans le rôle attendu pour la place restante, ou qui a déjà approuvé.

**Précisions E12.4a (ADR 0088).**
- E12.4a : la seconde approbation n'exécutait pas le retrait (`state: "approved"`). **Depuis E12.4b (ADR 0089)**, elle l'exécute dans sa transaction : réponse `200` avec `state: "executed"` et `executed_at` ; la page passe à `withdrawn` (seul `state` change, numéro réservé), journal `PAGE_WITHDRAWN`, évènement `PageWithdrawn`. L'état `approved` ne s'observe plus.
- États : `awaiting_approvals`, `approved`, `executed`, `cancelled`, dérivés des dates.
- Réponse complète (`WithdrawalOut`) : `id`, `page_id`, `state`, `reason_code`, `reason_text`, `public_notice`, `crypto_shred`, `requested_by`, `requested_at`, `approvals`, `executed_at`, `cancelled_at` et `can` (`approve`, `cancel`). Jamais le contenu de la page.
- Textes : `reason_text` de 10 à 2000 caractères et `public_notice` de 10 à 500, espaces de bord retirés. `crypto_shred` n'est accepté que pour `legal_obligation` et `personal_data` (DB-15). Sinon `422 VALIDATION_ERROR` sur chaque champ fautif.
- Sièges : l'administrateur prend le siège `org_admin`, l'archiviste le siège `archivist`. Une personne qui a les deux rôles prend d'abord le siège administrateur.
- Le demandeur n'approuve que si aucun autre membre actif n'a le rôle du siège (décision B). Dans ce cas, le journal porte `requester_approved: true`.
- Un auteur sans `page.withdraw.approve` reçoit `403`.
- Une demande annulée, ou dont les deux sièges sont remplis, renvoie `WITHDRAWAL_APPROVAL_INVALID`.
- `GET /withdrawal-requests?state=` accepte `open`, `awaiting_approvals`, `approved`, `executed` et `cancelled`. Le résultat est paginé par curseur, du plus récent au plus ancien. Les approbateurs voient toutes les demandes de l'organisation, les autres membres seulement les leurs.
- `cancel` : `403` pour un approbateur qui n'est ni le demandeur ni l'administrateur. Rejouer l'annulation d'une demande déjà annulée renvoie `200` sans rien changer.

---

## 10. API publique `/public/v1`

Servie par `public-api`, lecture seule sur `kimoko_public` et le bucket `public`. Identification par **slugs et numéros de page** ; aucun identifiant interne privé.

### 10.1 Catalogue

| Méthode | Chemin | Succès | Description |
|---|---|---|---|
| GET | `/organizations` | 200 | Organisations ayant au moins une publication active |
| GET | `/organizations/{org_slug}` | 200 | Présentation |
| GET | `/publications?org=&type=&category=&from=&to=&q=&sort=&cursor=` | 200 | Catalogue |
| GET | `/publications/{org_slug}/{slug}` | 200 | Métadonnées, nombre de pages publiques, conditions, expiration |
| GET | `/publications/{org_slug}/{slug}/pages?order=number\|chronology&cursor=` | 200 | Pages publiques (P8) |
| GET | `/publications/{org_slug}/{slug}/pages/{number}` | 200 | Page publique (§10.2) |
| GET | `/publications/{org_slug}/{slug}/pages/{number}/files/{kind}` | 302 | Redirection vers l'objet public (`light_copy`, `thumbnail`, `public_copy` seulement si téléchargement autorisé, sinon `404`) |
| GET | `/publications/{org_slug}/{slug}/pages/{number}/blocks/{position}/media` | 302 | Redirection vers le média d'un bloc (copie légère d'une image, PDF nettoyé d'un bloc PDF) ; `404` s'il n'y en a pas (ADR 0075) |
| GET | `/publications/{org_slug}/{slug}/pages/{number}/positions` | 200 | Positions publiques des mots (surlignage) |
| GET | `/search?q=&org=&type=&category=&from=&to=&cursor=` | 200 | Recherche multi-organisations (P9) |
| GET | `/cite/{org_slug}/{slug}/{number}?format=text\|ris\|bibtex\|csl-json` | 200 | Citation stable |
| GET | `/reports/challenge` | 200 | Jeton anti-robot du formulaire de signalement (§10.3, API-18, ADR 0086) |
| POST | `/reports` | 202 | Signalement (§10.3) |
| GET | `/health` | 200 | Santé du service public |

Précisions de la réalisation (E11.4a, ADR 0074) :

- `limit` : 1 à 200, 50 par défaut (hors plage : `422 VALIDATION_ERROR`). `cursor` : curseur signé, lié à l'endpoint, au tri et aux filtres ; un curseur altéré, expiré ou d'une autre requête est refusé (`400 INVALID_CURSOR`). Réponse des listes : `{ "items": [...], "next_cursor": chaîne ou null }`.
- `/organizations` : tri par slug, pagination par curseur ; seules les organisations ayant au moins une publication active (non expirée) y figurent, sinon `404` sur `/organizations/{org_slug}`.
- `/publications` : `org` (slug), `type` (type de document) et `category` : égalité exacte. `q` : sous-chaîne du titre ou de la description, sans casse ; `%` et `_` sont des caractères littéraux. `from` et `to` (dates `AAAA-MM-JJ`) : la période des dates du document chevauche l'intervalle ; une publication sans date est exclue dès qu'un filtre de date est donné.
- `sort` : `recent` (défaut, date de publication décroissante), `title` (titre croissant), `date` (début de la période du document croissant, publications sans date en dernier). L'identifiant interne départage les ex æquo sans être exposé.
- Aucun compteur exact n'est exposé, sauf `public_page_count` d'une publication.
- Réponses `200` : `Cache-Control: public, s-maxage=300`, `ETag` faible (`If-None-Match` correspondant : `304` sans corps), `Surrogate-Key: pub-<publication_id>` sur le détail et sur la liste (une clé par publication listée). CORS : `GET` depuis toute origine, sans cookie.
- Une publication inactive, ou dont `expires_at` est dépassé, répond `404` dès maintenant, sans attendre la tâche quotidienne d'expiration (E12).
- `GET /ready` sonde la base publique et le bucket `public` (compte lecteur).

Une publication **retirée ou expirée** répond `404` ; une publication **suspendue** répond `404` également (aucune mention publique de la modération) 🔷 API-17. Une **page retirée** (H-02) répond `200` avec `withdrawn_notice` et sans blocs.

### 10.2 Page publique

```json
{
  "publication": { "org": { "slug": "labo-histoire-mouyondzi", "name": "Laboratoire …" },
                   "slug": "mouyondzi", "title": "Mouyondzi — mémoire du village" },
  "number": 12,
  "title": "Le marché de 1958",
  "date": { "start": "1958-01-01", "end": "1958-12-31", "precision": "year", "label": "1958" },
  "archived_at": "2026-11-23T10:14:03Z",
  "citation": { "text": "Mouyondzi, page 12, archivée le 23/11/2026",
                "public_identifier": "labo-histoire-mouyondzi/mouyondzi/p/12" },
  "permalink": "https://portail.example/p/labo-histoire-mouyondzi/mouyondzi/12",
  "is_partial": false,
  "blocks": [
    { "position": 1, "type": "text", "html": "<p>…</p>",
      "trust": { "status": "documented_fact", "origin": "human", "validation_level": "validated",
                 "validated_by": "…", "validated_at": "…" },
      "unsourced": false,
      "sources": [ { "type": "oral_source", "type_label": "Source orale", "reference": "Entretien avec …, 2025" } ],
      "attribution_labels": [ { "scheme": "local-contexts", "code": "TK-A", "label": "Attribution TK" } ] },
    { "position": 2, "type": "image",
      "media": { "light": "…/files/light_copy", "thumbnail": "…/files/thumbnail" },
      "caption": "…", "trust": { }, "unsourced": true, "sources": [] }
  ],
  "erratum": { "number": 57, "permalink": "…" },
  "corrects": null,
  "withdrawn_notice": null,
  "download_allowed": false,
  "public_sha256": "…",
  "navigation": { "previous_number": 11, "next_number": 14 }
}
```

- Les numéros publics sont les **numéros définitifs** : si les pages 12 et 13 ne sont pas publiées, la navigation saute ces numéros ; la citation reste identique à la citation privée.
- `html` est assaini à la génération (liste blanche de balises) ; aucun script, aucun style en ligne.
- Le statut, l'origine, la validation et « Non sourcé » sont **toujours** présents (INV-8).

Précisions de la réalisation (E11.4b, ADR 0075) :

- **Média** : `pub.block` ne garde qu'un fichier par bloc. `media.light` pointe vers `…/pages/{number}/blocks/{position}/media` (et non vers `…/files/light_copy`, qui ne distingue pas deux images d'une page) ; `media.thumbnail` vaut `null` en phase 1. Écart à l'exemple ci-dessus.
- **`date.label`** n'est pas renvoyé : `start`, `end` et `precision` suffisent, le formatage est laissé au client (énumérations traduites côté client, §2). Écart à l'exemple ci-dessus.
- **Redirections** (`files/{kind}` et média de bloc) : `302` vers une URL présignée du bucket `public` (compte lecteur, valide 300 s) avec `Cache-Control: no-store`. `public_copy` seulement si `download_terms = download_allowed`, sinon `404` ; une clé absente répond `404` (la copie légère d'une page n'existe pas en phase 1, ADR 0069).
- **Positions** : lues dans le bucket par l'API et renvoyées en JSON (`200`, en-têtes de cache publics, `ETag`), sans redirection ; `404` s'il n'y en a pas ; un objet de plus de 20 Mio est traité comme absent.
- **Liste des pages** : `order=number` (défaut) ou `chronology` (pages sans date en dernier, puis par numéro), pagination par curseur ; champs : `number`, `title`, `date`, `is_partial`, `withdrawn`, `thumbnail`.
- **Page** : `erratum` et `corrects` valent `{ "number", "permalink" }` ; permalien `{KIMOKO_PUBLIC_URL}/p/{org}/{slug}/{numéro}` ; la citation est celle enregistrée (H-18).
- **`/cite`** : `format=text` (`text/plain`, citation et permalien), `ris` (`application/x-research-info-systems`, fins de ligne CRLF, `TY  - GEN`), `bibtex` (`application/x-bibtex`, `@misc`, caractères échappés), `csl-json` (`application/vnd.citationstyles.csl+json`, type `document`, `issued` en `date-parts` selon la précision de la date).

Précisions de la réalisation (E11.4c, ADR 0076) :

- **`/search`** : `q` obligatoire, 1 à 200 caractères après suppression des blancs (`422` sur `q`) ; `limit` de 1 à 100 (défaut 50) ; `type` filtre sur le type de document, `category` sur la catégorie ; `from` et `to` portent sur la date de début de la page (une page sans date est exclue dès qu'un des deux est donné ; `from` postérieur à `to` : `422` sur `from`). Curseur lié à `q` et aux filtres (`400 INVALID_CURSOR` sinon).
- **Périmètre** : pages de publications actives et non expirées à l'heure de la requête, mentions de pages retirées exclues ; tout est calculé dans une seule requête filtrée (INV-4, INV-9).
- **Classement** : une page n'est trouvée que par son texte publié ; son titre ajoute 0,5 au rang (`ts_rank_cd`), comme en privé.
- **Réponse** : `{ "items": [...], "next_cursor", "total_estimate" }` ; chaque résultat : `publication` (`org`, `slug`, `title`), `number`, `title`, `date`, `snippet` (seule balise `<mark>`), `citation`, `permalink`, `page` (chemin de la page dans l'API). Pas de `highlights` en phase 1 (le portail utilise `…/positions`). `total_estimate` est plafonné à 1 000.
- En-têtes de cache publics ; `Surrogate-Key` des publications présentes. `q` n'est jamais journalisé (DEP-10).

### 10.3 Signalement

```json
// POST /public/v1/reports
{ "publication": "labo-histoire-mouyondzi/mouyondzi", "page_number": 12,
  "reason": "personal_data", "message": "…", "contact": "…", "challenge_token": "…" }
// 202
{ "received": true }
```

- Écrit uniquement dans `pub.incoming_report` (ARCH-07) ; la réponse ne confirme jamais l'existence d'une page non publiée (toujours `202` si la forme est valide).
- `challenge_token` : preuve anti-robot légère délivrée par le portail 🔷 API-18.
- Débit : 5 signalements par heure et par adresse IP.

Précisions de la réalisation (E12.2a, ADR 0086) :

- **Jeton** : `GET /public/v1/reports/challenge` → `200 { "challenge_token" }`, `Cache-Control: no-store`. Jeton signé (HMAC-SHA256 : date d'émission et nonce aléatoire) par une clé propre à `public-api` (`REPORT_CHALLENGE_KEY_FILE`) ; aucune clé partagée avec la zone privée, aucun service tiers. Il se dépense **une fois**, entre 3 secondes et 30 minutes après son émission (nonces dépensés gardés en mémoire de l'instance, comme le débit, ADR 0074).
- **Refus** : `400 REPORT_CHALLENGE_INVALID` si l'en-tête `Origin` n'est pas celle du portail (`KIMOKO_PUBLIC_URL`), ou si le jeton est absent, faux, trop jeune, trop vieux ou déjà dépensé. Corps mal formé : `422` (`publication` de la forme `{org}/{slug}`, `page_number` ≥ 1 facultatif, `reason` parmi `illegal`, `personal_data`, `rights`, `error`, `other`, `message` ≤ 4000 caractères et `contact` ≤ 320, facultatifs ; champ inconnu refusé).
- **Réponse** : `202 { "received": true }`, identique que la publication et la page existent ou non. Seul un signalement sur une publication active et non échue (et, si `page_number` est donné, sur une de ses pages qui n'est pas une mention de retrait) est écrit dans `pub.incoming_report` (INV-9) ; message et contact vides sont enregistrés `null`. Ni le message ni le contact ne sont journalisés.
- **Relève** (E12.2a2) : la tâche `publication.collect_incoming_reports` du publisher (toutes les 5 minutes) range chaque signalement dans `app.publication_report` de l'organisation émettrice (même `id`, contact chiffré, DB-13), écrit l'historique `REPORTED`, le journal `PUBLICATION_REPORTED` et une notification `publication_reported` à chaque `org_admin`, puis supprime la ligne publique. Le traitement par l'`org_admin` (`/publication-reports`) vient en E12.2b (précisions au §8.9).

### 10.4 Limitation de débit (indicative, paramétrable)

| Route | Limite |
|---|---|
| `/public/v1/search` | 60 requêtes / minute / IP |
| Autres `GET` publics | 300 requêtes / minute / IP |
| `POST /public/v1/reports` | 5 / heure / IP |
| `/oai` | 30 requêtes / minute / IP |
| API privée (par utilisateur) | 600 requêtes / minute ; `archive:preview` 30 / minute |

Réalisation (ADR 0074) : compteur en fenêtre fixe dans la mémoire de chaque instance, par adresse (celle de `X-Forwarded-For` posé par le proxy) ; la limite effective est multipliée par le nombre d'instances. Dépassement : `429 RATE_LIMITED` avec `Retry-After`. `/oai` suit sa règle depuis E11.5 (`GET` et `POST`) ; `POST /reports` suit la sienne depuis E12.2a (`RATE_LIMITS.public_reports`, ADR 0086), `GET /reports/challenge` celle des autres `GET`.

---

## 11. OAI-PMH `/oai`

| Élément | Valeur |
|---|---|
| Protocole | OAI-PMH 2.0 |
| Verbes | `Identify`, `ListMetadataFormats`, `ListSets`, `ListIdentifiers`, `ListRecords`, `GetRecord` |
| Format | `oai_dc` (Dublin Core) |
| Sets | Une organisation = un set (`setSpec` = slug) |
| Enregistrement | Une publication (`oai:<domaine>:<org_slug>/<doc_slug>`) |
| Suppressions | `deletedRecord=persistent` : une publication retirée ou expirée reste listée comme supprimée (`pub.oai_record`, DB-26) |
| Granularité | `YYYY-MM-DDThh:mm:ssZ` |
| Pagination | `resumptionToken` (100 enregistrements par réponse) |
| Source | Uniquement `pub.oai_record` |

Précisions de la réalisation (E11.5, ADR 0077) :

- **Méthodes** : `GET` et `POST` (`application/x-www-form-urlencoded`, 8 Kio au plus). Réponse `text/xml; charset=utf-8`, en-têtes de cache publics. Hors du contrat OpenAPI : le protocole la définit. Débit : 30 requêtes par minute et par adresse, `POST` compris (`429` problem+json).
- **Erreurs** : codes du protocole dans `<error>`, statut HTTP `200` (`badVerb`, `badArgument`, `cannotDisseminateFormat`, `idDoesNotExist`, `noRecordsMatch`, `badResumptionToken`) ; sur `badVerb` et `badArgument`, `<request>` ne reprend aucun argument. Un argument répété est un `badArgument`.
- **Statut lu avec la publication** : un enregistrement dont la publication est suspendue, expirée ou absente est servi comme supprimé (en-tête `status="deleted"`, sans métadonnées), même si `pub.oai_record` ne le marque qu'au retrait. Sa date est alors la plus récente de celle de l'enregistrement, de l'expiration passée et de la dernière modification de la publication.
- **Dates** : `from` et `until` au jour ou à la seconde (même granularité pour les deux) ; `until` est inclus jusqu'à la fin du jour ou de la seconde donnés. `earliestDatestamp` = plus ancienne date d'enregistrement.
- **Listes** : par identifiant ; `resumptionToken` signé (portée `oai`), qui reprend le verbe, `set`, `from` et `until` d'origine ; la dernière page d'une liste reprise porte un `resumptionToken` vide ; pas de `completeListSize` (aucun compteur public). `ListSets` n'est pas paginé.
- **`Identify`** : `repositoryName` = `KIMOKO_OAI_REPOSITORY_NAME` (`Kimoko` par défaut), `baseURL` = `KIMOKO_PUBLIC_URL` + `/oai`, `adminEmail` = `KIMOKO_OAI_ADMIN_EMAIL`.
- **Dublin Core** (écrit par le publisher) : `title`, `description`, `publisher` (l'organisation), `type` (type de document), `subject` (catégorie), `identifier` (`{org}/{slug}` et `{KIMOKO_PUBLIC_URL}/p/{org}/{slug}`), `date` (publication), `language`, `format` (`text/html`), `rights` (licence). Pas de `creator` (aucune donnée personnelle). Seuls les quinze éléments Dublin Core sont servis ; les caractères interdits en XML sont retirés.

---

## 12. Santé et exploitation

| Méthode | Chemin | Service | Description |
|---|---|---|---|
| GET | `/api/v1/health` | api | Vivacité (processus en marche) ; sans authentification |
| GET | `/api/v1/ready` | api | Disponibilité : base, stockage, Keycloak (JWKS), OpenBao joignables ; `503` sinon |
| GET | `/public/v1/health` | public-api | Vivacité |
| GET | `/public/v1/ready` | public-api | Base publique et bucket public joignables |
| GET | `/metrics` | tous | Prometheus, **non exposé par le proxy** (réseau interne uniquement) |

Les réponses de santé ne contiennent aucune version de dépendance ni information de configuration.

---

## 13. Table des codes d'erreur

Constantes dans `backend/src/kimoko/core/errors.py` ; libellés dans les catalogues i18n. Codes de `DOMAIN_MODEL.md` §13 complétés des codes techniques d'API.

| Code | HTTP | Origine |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Champs invalides (`errors[]`) |
| `MALFORMED_REQUEST` | 400 | JSON invalide |
| `ORGANIZATION_REQUIRED` | 400 | `X-Organization-Id` absent |
| `INVALID_CURSOR` | 400 | Curseur invalide ou expiré |
| `REPORT_CHALLENGE_INVALID` | 400 | Signalement refusé : origine autre que le portail, ou jeton anti-robot absent, faux, trop jeune, expiré ou déjà utilisé (API-18, ADR 0086) |
| `UNAUTHENTICATED` | 401 | Jeton absent ou invalide |
| `FORBIDDEN_ACTION` | 403 | Action interdite sur une ressource lisible (API-02) |
| `MFA_REQUIRED` | 403 | Permission d'un rôle sensible exercée sans second facteur (`SECURITY_MODEL.md` SEC-01) |
| `NOT_FOUND` | 404 | Inexistant **ou** inaccessible |
| `PAGE_SEALED` | 409 | Page archivée ou retirée |
| `DOCUMENT_SEALED` | 409 | Document scellé |
| `ARCHIVE_TOKEN_INVALID` | 409 | Jeton d'archivage invalide |
| `ARCHIVE_TOKEN_STALE` | 409 | Brouillon modifié depuis l'aperçu |
| `ARCHIVE_PRECHECK_FAILED` | 422 | Contrôles préalables en échec (`checks[]`) |
| `ARCHIVE_CONFIRMATION_REQUIRED` | 422 | Confirmation absente |
| `BULK_ORDER_INVALID` | 422 | Archivage groupé hors de l'ordre affiché |
| `DRAFT_PAGES_REMAIN` | 409 | Scellement avec brouillons (`draft_page_ids`) |
| `NO_ARCHIVED_PAGE` | 409 | Scellement sans page archivée |
| `SEAL_CONFIRMATION_INVALID` | 422 | Texte de confirmation incorrect |
| `SLUG_TAKEN` | 409 | Slug déjà utilisé |
| `SLUG_FROZEN` | 409 | Slug figé (DOM-01) |
| `ERRATUM_TARGET_INVALID` | 422 | Page à corriger invalide (DOM-03) |
| `REORDER_SET_MISMATCH` | 422 | La liste ne contient pas exactement les brouillons |
| `FILE_NOT_CLEAN` | 422 | Fichier non vérifié ou non sain |
| `FILE_TOO_LARGE` | 422 | Taille au-delà de la limite |
| `UNSUPPORTED_MEDIA_TYPE` | 415 | Type non autorisé |
| `UPLOAD_HASH_MISMATCH` | 422 | Empreinte différente de l'annonce |
| `UPLOAD_INCOMPLETE` | 422 | Parts manquantes |
| `UPLOAD_EXPIRED` | 409 | Téléversement expiré |
| `IMPORT_IN_PROGRESS` | 409 | Un import du document n'est pas terminé (R13) |
| `IMPORT_NOT_REVIEWABLE` | 409 | Import hors de l'état `awaiting_review` |
| `IMPORT_PAGES_NOT_REVIEWED` | 422 | Pages non revues (liste) |
| `SOURCE_PAGE_NOT_ARCHIVED` | 422 | Source renvoyant à une page non archivée |
| `DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE` | 422 | INV-7 |
| `VALIDATION_TRANSITION_FORBIDDEN` | 403 | Transition non autorisée pour ce rôle |
| `AI_CANNOT_VALIDATE` | 403 | Validation par l'IA |
| `CONSENT_REQUIRED` | 422 | Consentement manquant ou invalide |
| `CONSENT_PROOF_REQUIRED` | 422 | Preuve manquante (`community_fpic`) |
| `CONSENT_ALREADY_REVOKED` | 409 | Déjà révoqué |
| `SCOPE_NOT_ARCHIVED` | 422 | Périmètre non archivé |
| `SACRED_NOT_PUBLISHABLE` | 422 | Contenu sacré ou réservé |
| `DECLARATION_REQUIRED` | 422 | Déclaration non acceptée ou version périmée |
| `RIGHTS_REQUIRED` | 422 | Licence / droits de diffusion absents |
| `PUBLICATION_INVALID_TRANSITION` | 409 | Transition de publication interdite |
| `CHECK_NOT_OVERRIDABLE` | 409 | Décision humaine sur autre chose qu'un `uncertain` |
| `POLICY_NOT_WEAKENABLE` | 409 | Une organisation désactive une règle bloquante ou active une règle globale inactive |
| `REPORT_ALREADY_HANDLED` | 409 | Signalement déjà traité (E12.2b, ADR 0086) |
| `EXPORT_IN_PROGRESS` | 409 | Export du même document déjà en cours pour ce demandeur (E13.4b) |
| `WITHDRAWAL_ALREADY_OPEN` | 409 | Demande de retrait déjà ouverte |
| `WITHDRAWAL_ALREADY_EXECUTED` | 409 | Retrait déjà exécuté |
| `WITHDRAWAL_APPROVAL_INVALID` | 403 | Approbation invalide (DOM-14) |
| `PAGE_NOT_ARCHIVED` | 409 | Action réservée aux pages archivées |
| `LAST_ORG_ADMIN` | 409 | Retrait du dernier administrateur |
| `MEMBER_ALREADY_EXISTS` | 409 | Déjà membre |
| `OFFLINE_IRREVERSIBLE_FORBIDDEN` | 422 | Action irréversible via la synchronisation (DOM-15) |
| `DEPENDENCY_FAILED` | 422 | Opération de synchronisation dépendant d'une opération rejetée |
| `IDEMPOTENCY_KEY_REQUIRED` | 428 | Clé absente là où elle est obligatoire |
| `IDEMPOTENCY_KEY_REUSED` | 409 | Même clé, autre corps |
| `PRECONDITION_REQUIRED` | 428 | `If-Match` absent |
| `VERSION_CONFLICT` | 412 | Version obsolète (`server_version`) |
| `PAYLOAD_TOO_LARGE` | 413 | Corps trop gros |
| `PAGE_TOO_LARGE` | 413 | Fichiers de la page trop volumineux pour l'archivage (`ARCHIVE_MAX_PAGE_BYTES`, ADR 0031) |
| `RATE_LIMITED` | 429 | Débit dépassé |
| `QUOTA_EXCEEDED` | 429 | Quota IA (phase 2) |
| `PREVIEW_TIMEOUT` | 503 | Aperçu trop long |
| `SERVICE_UNAVAILABLE` | 503 | Maintenance ou dépendance indisponible |
| `INTERNAL_ERROR` | 500 | Erreur inattendue (sans détail) |

Correspondance avec les erreurs de la base : les messages des triggers (`page_sealed`, `document_sealed`, `erratum_target_invalid`, …, `DATABASE_DESIGN.md` §14) sont traduits par `core.errors` dans le code ci-dessus correspondant ; un message de trigger inconnu devient `INTERNAL_ERROR` et déclenche une alerte.

---

## 14. Endpoints réservés des phases 2 à 4

**Ne pas implémenter avant instruction** ; chemins réservés.

| Domaine | Endpoints |
|---|---|
| Passages et relations | `GET /api/v1/passages/{id}`, `GET /api/v1/passages/{id}/relations`, `POST /api/v1/passage-relations`, `POST /api/v1/passage-relations/{id}/validate` |
| Patrimoine de connaissances | `GET /api/v1/entities?kind=&q=`, `GET /api/v1/entities/{id}/sheet`, `POST /api/v1/entities/{id}/validate`, `POST /api/v1/entities:merge`, `GET /api/v1/graph?entity_id=&depth=` |
| Annotations et contestation | `POST /api/v1/blocks/{id}/source-annotations` (H-22), `POST /api/v1/contestations` |
| Recherche par le sens | `GET /api/v1/search?mode=semantic\|hybrid` |
| Immersion | `POST /api/v1/immersions`, `GET/PATCH /api/v1/immersions/{id}`, `PUT /api/v1/immersions/{id}/configuration`, `POST /api/v1/immersions/{id}/explore`, `GET /api/v1/immersions/{id}/excerpts`, `PATCH /api/v1/immersions/{id}/excerpts/{excerpt_id}`, `POST /api/v1/immersions/{id}/dialogue` (SSE), `POST /api/v1/immersions/{id}/other-side`, `POST /api/v1/immersions/{id}/deliverables`, `POST /api/v1/immersions/{id}/pause` · `/resume` |
| Idées | `POST /api/v1/ideas`, `PATCH /api/v1/ideas/{id}`, `POST /api/v1/ideas/{id}/advance`, `POST /api/v1/ideas/{id}/votes`, `POST /api/v1/ideas/{id}/share` |
| Veille, transmission | `/api/v1/watch-topics`, `/api/v1/alerts`, `/api/v1/learning-paths` |
| Public | `GET /public/v1/entities/{id}/sheet` (pages publiées uniquement), `POST /public/v1/immersions` (visiteur, H-05) |

---

## 15. Contrat OpenAPI, clients générés et tests

### 15.1 Génération et versionnement

- FastAPI génère `openapi-private.json` (`main_api.py`) et `openapi-public.json` (`main_public_api.py`) ; `make openapi` les écrit dans `contracts/` et régénère `frontend/packages/api-private` et `api-public` (`openapi-typescript` + `openapi-fetch`).
- Chaque endpoint déclare : `operation_id` (`<module>_<verbe>_<objet>`, ex. `archiving_archive_page`), `tags` (module), schémas de requête et de réponse, **toutes** les réponses d'erreur possibles avec leur `code`, en-têtes requis (`Idempotency-Key`, `If-Match`, `X-Organization-Id`).
- Les descriptions des opérations et des champs sont en **français** ; les noms en anglais.
- Les schémas Pydantic interdisent les champs inconnus (`extra="forbid"`) en entrée.

### 15.2 Règles de compatibilité dans `/v1`

| Changement | Autorisé dans `/v1` ? |
|---|---|
| Ajouter un endpoint, un champ de réponse, un paramètre facultatif, une valeur d'énumération en réponse documentée comme extensible | Oui |
| Ajouter un code d'erreur | Oui (le client traite les codes inconnus génériquement) |
| Renommer, supprimer ou changer le type d'un champ ; rendre obligatoire un champ facultatif ; changer un code d'erreur existant | **Non** → `/v2` + ADR |

### 15.3 Tests

| Test | Vérifie |
|---|---|
| `tests/contract/test_openapi_snapshot.py` | Le contrat généré est identique à `contracts/*.json` (sinon : `make openapi` et revue du diff) |
| Schemathesis (`tests/contract/`) | Fuzzing des endpoints à partir du contrat : aucune `500`, réponses conformes au schéma |
| `tests/contract/test_error_codes.py` | Tout `code` renvoyé par l'API figure dans §13 et dans `core/errors.py` |
| `tests/security/test_not_found_parity.py` | Une ressource d'une autre organisation et une ressource inexistante donnent des réponses **identiques** |
| `tests/security/test_public_api_canary.py` | Aucune chaîne canari privée dans aucune réponse publique (toutes les routes, y compris OAI et citations) |
| Tests d'idempotence | Rejouer `archive`, `seal`, `authorize`, `accept`, `sync/drafts` avec la même clé donne la même réponse et un seul effet |
| Tests de concurrence | Deux `PATCH` avec le même `If-Match` : un `200`, un `412` |

---

## 16. Précisions API-xx

À reporter dans un ADR au moment de l'epic concerné.

| ID | Précision | Raison |
|---|---|---|
| API-01 | Convention `:verbe` pour les opérations de collection et les variantes d'action | Cohérence avec les chemins déjà fixés par le dossier (`archive:preview`, `pages:reorder`) |
| API-02 | `403` seulement quand l'utilisateur peut lire la ressource ; sinon `404` | Ne jamais révéler l'existence d'une ressource inaccessible |
| API-03 | ETag dérivé de `(id, updated_at)` de la ressource racine | Pas de colonne de version dédiée dans le schéma |
| API-04 | Objet `can` dans les réponses | L'interface n'affiche que les actions permises ; le serveur revérifie toujours |
| API-05 | Code `LAST_ORG_ADMIN` | Une organisation garde toujours au moins un administrateur |
| API-06 | Ressource `/exports/{id}` | L'export est un traitement long |
| API-07 | `POST /blocks/{id}/trust` (au lieu de `/status`) | Le même appel change statut et validation ; nom aligné sur `TrustBadges` |
| API-08 | `POST /pages/{id}/seal:verify` | Vérification d'intégrité à la demande, asynchrone |
| API-09 | `POST /uploads/{id}/parts:refresh` | Reprise d'un téléversement après expiration des URL en connexion faible |
| API-10 | `PATCH /imports/{id}/pages/{index}` | Saisie des métadonnées de page pendant la revue (DOM-10) |
| API-11 | Routes de modération sous `/platform/*` pour l'exploitant | Contexte de plateforme sans organisation active (DB-04) |
| API-12 | Une organisation peut paramétrer, pas désactiver, une règle globale bloquante | Un paramètre ne peut pas affaiblir un invariant |
| API-13 | Archivage groupé limité à 50 pages par appel | Durée de requête bornée |
| API-14 | Blocs `sacred` / `restricted` exclus d'office de la résolution du périmètre | INV-12, au plus tôt |
| API-15 | Acceptation d'import asynchrone (`202`) | Imports de plusieurs centaines de pages |
| API-16 | `create_document` (et autres types) dans la synchronisation | P11 : « créer un document » hors ligne (critère E14) |
| API-17 | Publication suspendue, retirée ou expirée → `404` public | Pas de mention publique de la modération ; OAI expose les suppressions |
| API-18 | Jeton anti-robot léger pour les signalements | Limiter les abus sans service tiers |
