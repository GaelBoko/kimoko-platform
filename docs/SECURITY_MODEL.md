# SECURITY_MODEL.md — Modèle de sécurité de Kimoko

> **Pack Claude Code**, fichier 6/8 · **Version** 1.0 — 30/11/2026 · **Emplacement** : `docs/SECURITY_MODEL.md`
> **Dérivé de** : `docs/dossier-technique.md` (§2, §5, §8.3, §8.11, §12.4, §13) ; aligné sur `ARCHITECTURE.md`, `DOMAIN_MODEL.md`, `DATABASE_DESIGN.md` et `API_SPECIFICATION.md`.
> **Lire avant de** : toucher aux droits, à l'authentification, aux données personnelles ou communautaires, aux fichiers, au chiffrement, aux journaux, à la publication, à l'IA, ou exposer une donnée par un nouveau canal (endpoint, recherche, compteur, export, notification).

Ce document est **la référence de sécurité**. Il dit ce que l'on protège, contre qui, et par quels mécanismes ; il fixe la matrice des permissions et les règles que tout code doit respecter. Les mécanismes de base de données (rôles, RLS, triggers) sont détaillés dans `DATABASE_DESIGN.md` ; les codes HTTP et en-têtes dans `API_SPECIFICATION.md` ; l'infrastructure (réseaux, secrets, sauvegardes) dans `DEPLOYMENT.md`.

**Marqueurs** : ✅ décision de Gael · 🟡 H-xx hypothèse du dossier technique · 🔷 ARCH / DOM / DB / API-xx précisions des fichiers précédents · 🔷 **SEC-xx** précision apportée par ce document (à reporter dans un ADR au moment de l'epic concerné).

---

## Sommaire

1. [Ce que l'on protège](#1-ce-que-lon-protège)
2. [Modèle de menaces](#2-modèle-de-menaces)
3. [Principes de sécurité](#3-principes-de-sécurité)
4. [Authentification](#4-authentification)
5. [Autorisation : rôles et permissions](#5-autorisation--rôles-et-permissions)
6. [Mise en œuvre de l'autorisation (`AccessPolicy`)](#6-mise-en-œuvre-de-lautorisation-accesspolicy)
7. [Isolation entre organisations](#7-isolation-entre-organisations)
8. [Séparation de la zone publique](#8-séparation-de-la-zone-publique)
9. [Chiffrement et gestion des clés](#9-chiffrement-et-gestion-des-clés)
10. [Intégrité et preuve](#10-intégrité-et-preuve)
11. [Journal d'audit](#11-journal-daudit)
12. [Fichiers et traitements documentaires](#12-fichiers-et-traitements-documentaires)
13. [Sécurité applicative](#13-sécurité-applicative)
14. [Données personnelles, consentements, savoirs communautaires](#14-données-personnelles-consentements-savoirs-communautaires)
15. [Publication et modération](#15-publication-et-modération)
16. [Application hors connexion (PWA)](#16-application-hors-connexion-pwa)
17. [IA (phase 2, règles fixées dès maintenant)](#17-ia-phase-2-règles-fixées-dès-maintenant)
18. [Sécurité d'exploitation](#18-sécurité-dexploitation)
19. [Gestion des incidents](#19-gestion-des-incidents)
20. [Tests et vérifications de sécurité](#20-tests-et-vérifications-de-sécurité)
21. [Conformité et référentiels](#21-conformité-et-référentiels)
22. [Précisions SEC-xx](#22-précisions-sec-xx)

---

## 1. Ce que l'on protège

| Actif | Propriété à garantir | Gravité d'une atteinte |
|---|---|---|
| **Pages archivées** (contenu, fichiers, manifeste, sceau) | **Intégrité** absolue, **disponibilité** à long terme, confidentialité tant que non publiées | Critique : la plateforme perd sa raison d'être (preuve) |
| **Brouillons** | Confidentialité (auteur et invités seulement, R1) | Élevée |
| **Contenus non publiés** d'une organisation | Confidentialité vis-à-vis des autres organisations, du public, de l'administration centrale | Critique (INV-3, INV-5, INV-9) |
| **Savoirs communautaires et sacrés** | Confidentialité, respect des consentements (CARE) | Critique (atteinte irréparable à une communauté) |
| **Données personnelles** (personnes représentées, consentements, comptes) | Confidentialité, minimisation, droits des personnes | Élevée (obligations légales) |
| **Journal d'audit** | Intégrité (ajout seul, chaîne), disponibilité | Élevée (perte de la traçabilité) |
| **Clés de chiffrement** (KEK, DEK) | Confidentialité, disponibilité (une clé perdue = données perdues) | Critique |
| **Portail public** | Disponibilité, intégrité de ce qui est affiché (pas de défiguration), exactitude des mentions (« Non sourcé », statuts) | Moyenne à élevée |
| **Comptes et sessions** | Authenticité, non-usurpation | Élevée |

---

## 2. Modèle de menaces

### 2.1 Acteurs de menace

| Acteur | Capacités supposées | Exemples |
|---|---|---|
| Visiteur anonyme malveillant | Accès réseau au portail et à l'API publique | Énumération, extraction d'un contenu privé par la recherche, déni de service, injection, abus du signalement |
| Utilisateur authentifié d'une autre organisation | Compte valide, accès à l'API privée | Accès horizontal aux fonds d'une autre organisation, déduction par compteurs |
| Membre de la même organisation | Rôle limité | Lecture des brouillons d'autrui, élévation de rôle, archivage ou publication sans droit |
| Contributeur invité | Accès à un document | Sortie de son périmètre, archivage (interdit, H-08) |
| Administrateur central / exploitant | Rôles de plateforme, accès à l'infrastructure | Consultation de fonds privés (interdite ✅), modification du journal |
| Auteur négligent | Droits légitimes | Publication de données personnelles, de savoirs sacrés, de métadonnées cachées |
| Fichier piégé | Contenu soumis à la plateforme | Virus, PDF avec JavaScript, bombe ZIP, exploitation d'un convertisseur (LibreOffice, Ghostscript, ffmpeg) |
| Attaquant ayant compromis un composant | Exécution de code dans un conteneur | Mouvement latéral vers la base privée ou le stockage d'archive |
| Fournisseur IA distant (phase 2) | Reçoit des données | Fuite de passages non autorisés, réutilisation pour l'entraînement |
| Perte ou vol d'appareil | Accès physique à un téléphone de terrain | Lecture des brouillons stockés hors connexion |

### 2.2 Menaces principales et parades

| ID | Menace | Parades (renvois) |
|---|---|---|
| T1 | Modification ou suppression d'une page archivée (y compris par un administrateur) | Triggers d'immutabilité, `REVOKE`, Object Lock, empreintes, journal chaîné, vérification périodique (§10) |
| T2 | Fuite d'un contenu privé vers le portail | Séparation physique des zones, publisher seul écrivain, copie publique générée, contrôles de publication, canaris (§8, §15, §20) |
| T3 | Accès d'une organisation aux données d'une autre | RLS `FORCE`, `TenantContext`, 404 uniforme, tests d'isolation (§7) |
| T4 | Fuite indirecte (compteurs, suggestions, extraits, temps de réponse) | Filtre de droits **dans** la requête avant tri et comptage, estimations, canaris sur compteurs (§6.4) |
| T5 | Élévation de privilège | Rôles lus en base, matrice testée, `AccessPolicy` unique, aucun droit dans les endpoints (§5, §6) |
| T6 | Publication de données personnelles ou sacrées | Sensibilité par bloc, consentements avant archivage, contrôles bloquants, `uncertain` ≠ succès, sacré jamais publiable (§14, §15) |
| T7 | Fichier malveillant | Vérification avant usage, ClamAV, conteneur de conversion isolé sans réseau, limites, nettoyage des métadonnées (§12) |
| T8 | Altération ou perte du journal | Ajout seul, chaînage, verrou, vérification quotidienne, ancrage RFC 3161 (ph. 2) (§11) |
| T9 | Perte des clés | OpenBao avec Shamir 2/3, sauvegarde chiffrée de la configuration, rotation sans perte (§9) |
| T10 | Usurpation de compte | OIDC + PKCE, MFA obligatoire pour les rôles sensibles, jetons courts, rotation (§4) |
| T11 | Compromission d'un conteneur | Moindre privilège par processus, réseaux séparés, pas de sortie réseau pour les traitements, secrets par service (§18, `DEPLOYMENT.md`) |
| T12 | Fuite vers un fournisseur IA | `AiGateway` unique, `AuthorizedPassage`, fournisseur distant désactivé par défaut, traces (§17) |
| T13 | Déni de service du portail | Cache, limitation de débit, pages légères, séparation des services public et privé (§13.7) |
| T14 | Vol d'appareil de terrain | Pas de secret durable sur l'appareil, purge locale à la déconnexion, révocation des sessions (§16) |

### 2.3 Hors périmètre de la phase 1

Attaquant contrôlant l'hôte physique ou l'hyperviseur ; compromission simultanée du rôle `app_rw` **et** de la logique applicative (la RLS ne protège pas contre un code qui fixe lui-même une autre organisation, `DATABASE_DESIGN.md` §4.6) ; menaces étatiques ciblées. Ces risques sont réduits par l'exploitation (§18) et seront réévalués après le pilote.

---

## 3. Principes de sécurité

1. **Défense en profondeur à deux niveaux** : chaque invariant est garanti par l'application **et** par la base ou par construction (`CLAUDE.md` §3).
2. **Refus par défaut** : aucune permission implicite ; rien n'est public par défaut ✅ ; tout nouvel endpoint, table ou bucket commence sans droit.
3. **Moindre privilège** : chaque processus n'a que les accès dont il a besoin (`ARCHITECTURE.md` §3.3).
4. **Séparation physique** plutôt que filtrage pour la zone publique.
5. **Droits avant tout traitement** (R21) : lecture, recherche, comptage, export, notification, IA.
6. **Ne jamais révéler l'existence** d'une ressource inaccessible (404 uniforme).
7. **Minimisation** : pas de contenu documentaire ni de donnée personnelle dans les journaux, événements, erreurs, métriques.
8. **Incertain = échec** (INV-11) ; une vérification non faite n'est jamais un succès.
9. **Traçabilité** de toute opération (R20).
10. **Sécurité par conception testée** : chaque règle de ce document a un test automatisé ou une vérification de CI.

---

## 4. Authentification

### 4.1 Fournisseur d'identité

| Élément | Choix |
|---|---|
| Fournisseur | Keycloak, realm unique `kimoko` |
| Protocole | OpenID Connect ; **Authorization Code + PKCE** pour la PWA (client public `kimoko-web`) |
| Fédération | Établissements comme *Identity Providers* (SAML / OIDC) ✅ « compte de l'établissement » |
| Comptes locaux | Autorisés (auteurs indépendants, communautés), inscription libre → organisation principale, rôle `visitor` ✅ |
| Clients | `kimoko-web` (public, PKCE) ; `kimoko-api` (audience des jetons, *bearer-only*) ; `kimoko-admin` (confidentiel, API d'administration Keycloak pour les invitations, droits limités à la création d'utilisateurs et aux actions requises) |
| Portail | Sans compte en phase 1 (aucune fonction personnelle publique) |

### 4.2 Politique des comptes

| Règle | Valeur |
|---|---|
| Mot de passe (comptes locaux) | ≥ 12 caractères, vérification contre une liste de mots de passe compromis (politique Keycloak), pas de règle de composition imposée |
| MFA | **Obligatoire** pour `org_admin`, `archivist`, `central_supervisor`, `platform_operator` ; recommandée pour les autres (TOTP ou WebAuthn) |
| Vérification de l'e-mail | Obligatoire |
| Verrouillage | Protection contre la force brute de Keycloak (délais progressifs) |
| Désactivation | `app_user.disabled_at` + désactivation Keycloak ; sessions révoquées ; l'historique reste attribué |
| Comptes de service | Aucun compte humain partagé ; les workers n'ont pas d'identité OIDC (acteur système `system:<processus>` dans le journal) |

🔷 **SEC-01** — Le MFA est exigé côté application : un utilisateur dont le jeton ne porte pas `acr`/`amr` attestant un second facteur ne peut pas exercer les permissions d'un rôle sensible (réponse `403 MFA_REQUIRED`), même si le rôle lui est attribué.

### 4.3 Jetons et sessions

| Élément | Valeur |
|---|---|
| Jeton d'accès | JWT signé (RS256/ES256), durée **5 minutes**, audience `kimoko-api` |
| Jeton de rafraîchissement | Rotation à chaque usage, durée d'inactivité 12 h, durée maximale 7 jours ; réutilisation d'un ancien jeton → révocation de la session |
| Stockage côté PWA | Jeton d'accès **en mémoire** ; jeton de rafraîchissement géré par la bibliothèque OIDC (stockage de session) — jamais dans IndexedDB avec les brouillons |
| Validation côté API | Signature (JWKS en cache, rotation de clés prise en charge, `RS256`/`ES256` seulement), `iss`, `aud`, `exp`, `nbf`, horloge tolérée ± 30 s ; jeu de clés lu à l'adresse interne `OIDC_JWKS_URL` ; tout échec → `401 UNAUTHENTICATED` (ADR 0014) |
| Second facteur | `acr` ∈ `OIDC_MFA_ACR_VALUES` ou `amr` contenant `mfa`, `otp`, `hwk`, `swk` ou `sms` (H-26, ADR 0014) |
| Rôles | **Jamais lus dans le jeton** : chargés en base à chaque requête |
| Déconnexion | Révocation Keycloak + purge des données locales (§16) |
| Cookies | Aucun cookie d'authentification sur l'API → pas de CSRF possible sur l'API privée |

### 4.4 Provisionnement et invitations

- Premier appel d'un sujet inconnu : création `app_user` + adhésion `visitor` à l'organisation principale (`USER_PROVISIONED`).
  Recherche par `keycloak_sub` dans le périmètre personnel sans utilisateur (H-25), puis création dans une transaction dont `app.current_org_id` = organisation principale ; idempotent en concurrence (le perdant relit l'utilisateur créé). Jeton sans e-mail → `401` ; compte désactivé (`disabled_at`) → `401` ; organisation principale absente (installation non amorcée) → `503`.
- Invitation par un `org_admin` : compte créé dans Keycloak avec actions requises (vérification de l'e-mail, mot de passe, MFA selon le rôle) ; les rôles sont attribués **dans l'application**, à l'acceptation. Mise en œuvre (E1.5e, H-28, ADR 0016) : table `invitation` sous RLS d'organisation ; la personne invitée lit ses invitations dans son périmètre personnel (politique `own_invitation`, par son identifiant Keycloak) et les accepte explicitement (`POST /me/invitations/{id}:accept`) ; un compte déjà actif ne reçoit jamais de lien de réinitialisation, mais un court e-mail de Kimoko qui l'invite à se connecter pour accepter (E2.6c, sans rôle ni lien d'action).
- Rôle sensible attribué : l'application place le compte dans le groupe Keycloak `mfa-required`, que le flux de connexion utilise pour exiger le second facteur (H-27, ADR 0015, E1.5). La première connexion enrôle TOTP sans attester un second facteur : l'API répond `403 MFA_REQUIRED` jusqu'à la reconnexion.
- L'organisation active est choisie par l'utilisateur (`X-Organization-Id`) et vérifiée contre ses adhésions actives.
- Passerelle d'administration (E1.5c) : `identity.providers.keycloak` (interface `IdentityProvider`), client `kimoko-admin` par `client_credentials`, adresse interne `KEYCLOAK_ADMIN_URL`. Opérations idempotentes : trouver ou créer un compte (sans rôle, actions `VERIFY_EMAIL` et `UPDATE_PASSWORD`, adresse en minuscules), envoyer l'e-mail d'activation (lien valable 3 jours), entrer ou sortir du groupe `mfa-required`. Toute panne de Keycloak donne `503 SERVICE_UNAVAILABLE`, journalisée sans e-mail ni jeton (SEC-06). Le compte de service ne peut ni modifier le realm, ni créer de client ou de rôle, ni lire les flux (vérifié sur un Keycloak jetable).

---

## 5. Autorisation : rôles et permissions

### 5.1 Rôles

| Rôle | Portée | Phase | MFA |
|---|---|---|---|
| `visitor` | Organisation principale | 1 | recommandée |
| `author` | Organisation | 1 | recommandée |
| `guest_contributor` | **Document** (`document_member`) | 1 (H-08) | recommandée |
| `archivist` | Organisation | 1 | **obligatoire** |
| `validator` | Organisation | 2 | recommandée |
| `org_admin` | Organisation | 1 | **obligatoire** |
| `central_supervisor` | Plateforme, **aucun contenu privé** | 1 | **obligatoire** |
| `platform_operator` | Plateforme, **aucun contenu privé** | 1 | **obligatoire** |

Un utilisateur peut cumuler des rôles ; ses permissions sont l'union de celles de ses rôles **dans l'organisation active**, plus celles d'invité sur les documents concernés.

### 5.2 Qualificatifs de portée

| Qualificatif | Signification |
|---|---|
| ✔ | Autorisé sur toute ressource de l'organisation active (sous réserve des règles §5.4) |
| own | Seulement sur les documents dont l'utilisateur est l'auteur (`document.author_id`) |
| inv | Seulement sur les documents où il est contributeur invité actif |
| inst | Seulement sur les **fonds institutionnels** (`document.is_institutional`) |
| agg | Agrégats sans contenu seulement |
| — | Interdit |

### 5.3 Matrice des permissions (phase 1)

| Permission | visitor | guest_contributor | author | archivist | org_admin | central_supervisor | platform_operator |
|---|---|---|---|---|---|---|---|
| `public.read` (portail) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| `document.create` | — | — | ✔ | ✔ | ✔ | — | — |
| `document.read` | — | inv | own + archivé de l'org (H-21) | ✔ | ✔ | — | — |
| `document.update` | — | — | own | — | inst | — | — |
| `page.draft.write` | — | inv | own | inst (DOM-04) | inst (DOM-04) | — | — |
| `page.archive` | — | — | own | inst | inst | — | — |
| `document.seal` | — | — | own | — | inst | — | — |
| `document.import` | — | — | ✔ | ✔ | — | — | — |
| `document.invite` | — | — | own | — | ✔ | — | — |
| `document.export` | — | — | own | ✔ | — | — | — |
| `file.original.read` | — | inv | own + archivé de l'org | ✔ | ✔ | — | — |
| `source.create` | — | inv | own | ✔ | — | — | — |
| `source.type.confirm` | — | — | — | ✔ | — | — | — |
| `trust.change` (statut / validation, selon `validation_transition_rule`) | — | — | own | ✔ | — | — | — |
| `consent.manage` | — | — | own | ✔ | ✔ | — | — |
| `publication.request` | — | — | own | ✔ | — | — | — |
| `publication.authorize` | — | — | own ✅ | inst | ✔ | — | — |
| `publication.withdraw` | — | — | own | ✔ | ✔ | — | — |
| `publication.suspend` (H-12) | — | — | — | — | ✔ | — | ✔ (plateforme) |
| `publication.report.handle` | — | — | — | — | ✔ | — | — |
| `page.withdraw.request` (H-02) | — | — | own | ✔ | ✔ | — | — |
| `page.withdraw.approve` | — | — | — | ✔ (place archiviste) | ✔ (place admin) | — | — |
| `page.quarantine.read` | — | — | — | approbateurs de la demande | approbateurs de la demande | — | — |
| `search.private` | — | inv | own + archivé de l'org | ✔ | ✔ | — | — |
| `audit.read` | — | — | own (ses documents) | ✔ | ✔ | agg | technique (chaîne `platform`) |
| `audit.verify` | — | — | — | — | ✔ | — | ✔ (`platform`) |
| `fixity.read` (E13.2b) | — | — | — | ✔ | ✔ | — | — |
| `org.members.manage` | — | — | — | — | ✔ | — | — |
| `org.settings.manage` | — | — | — | — | ✔ | — | — |
| `policy.manage` | — | — | — | — | paramètres org (API-12) | ✔ règles globales | — |
| `quality.manage` (reprise OCR) | — | — | — | ✔ | — | — | — |
| `processing_register.manage` | — | — | — | — | ✔ | — | — |
| `platform.organizations.manage` | — | — | — | — | — | — | ✔ |
| `platform.metrics.read` | — | — | — | — | — | agg | agg |

Notes :
- « archivé de l'org » = pages `archived` des documents de l'organisation dont `internal_visibility = 'org'` ; jamais les brouillons d'autrui (R1, DOM-12).
- Un `archivist` lit les documents `restricted` (H-21) ; un `org_admin` aussi ; un `author` seulement s'il en est l'auteur ou invité 🔷 SEC-02.
- `central_supervisor` et `platform_operator` n'ont **aucune** permission de lecture de contenu privé, même en lecture seule, même « pour le support » ✅.
- Modération par l'exploitant (E13.5c, ADR 0095) : `publication.suspend` en contexte de plateforme sur une publication localisée par `app.platform_publication_locate` ou `app.platform_publication_find` (DB-25), qui ne rendent que l'identifiant, l'organisation et l'état d'une publication `published` ou `suspended`. L'écriture se fait dans une transaction de l'organisation limitée à la demande et à la publication, sans lire le document. Tout autre rôle : `403` ; sans second facteur : `403 MFA_REQUIRED` ; avec `X-Organization-Id` : `422`.
- Retrait exceptionnel (E12.4a, ADR 0088) : deux sièges, `org_admin` et `archivist`, tenus par deux personnes distinctes. **Pas de DPO** en phase 1, contrairement à H-02 qui citait « archiviste ou DPO » : écart signalé. Le demandeur n'approuve que s'il est le seul membre actif à tenir le rôle du siège (décision B, `requester_approved` journalisé). `page.withdraw.approve` exige le second facteur, comme les autres permissions de l'archiviste et de l'administrateur. La demande et sa file ne montrent jamais le contenu de la page ; seuls les approbateurs et le demandeur les lisent (`404` sinon). Exécution (E12.4b, ADR 0089) : à la seconde approbation, la page passe à `withdrawn` et `PAGE_WITHDRAWN` est journalisé (`withdrawal_id`, `document_id`, `reason_code`, `crypto_shred`) ; son contenu n'est plus servi par les lectures privées qu'à ses deux approbateurs. Quarantaine (E12.4b3, ADR 0090) : `page.quarantine.read` n'est accordée qu'aux deux personnes qui ont approuvé la demande exécutée, tant qu'elles tiennent leur rôle, avec le second facteur (`MFA_REQUIRED` sinon) ; `GET /pages/{id}` leur rend les blocs et le lien de fichier leur est ouvert, chaque lecture étant journalisée (`PAGE_QUARANTINE_READ` : `withdrawal_id`, `document_id`, `file_id` pour un fichier) ; les autres lecteurs de la page ne voient que la mention (`withdrawal`), et un fichier leur répond `404`. Le texte reconnu et les dérivés restent en `404` pour tous. Effacement (E12.4c, ADR 0091) : une fois la clé de la page effacée, la quarantaine se ferme aussi aux approbateurs (`withdrawal.content_erased`, aucun bloc, fichiers en `404`) ; `PAGE_CRYPTO_SHREDDED` (`withdrawal_id`, `document_id`, acteur `system:crypto-shred`) et `PAGE_DERIVATIVES_ERASED` (`withdrawal_id`, nombres de blocs vidés, de textes, de dérivés et de fichiers) sont journalisés sans texte.
- Journal de l'organisation (`GET /audit`, E13.1a, ADR 0099) : `audit.read` y suit la matrice, soit l'`org_admin` et l'`archivist`, avec second facteur (`JOURNAL_READER_ROLES`, `admin/policies.py`) ; aucun écart. La lecture par l'`author` du journal de ses documents (`own`) arrivera avec `GET /documents/{id}/audit`.
- Le `validator` (phase 2) s'ajoutera à `trust.change` et à la file de validation.

### 5.4 Règles transverses de ressource

| Règle | Effet |
|---|---|
| Brouillon (R1) | Lisible et modifiable par l'auteur du document et les invités actifs **seulement** ; sur un fonds institutionnel, l'archiviste ou l'administrateur voit et modifie aussi les seuls brouillons qu'il a créés (H-33, ADR 0023) |
| Document `restricted` (H-21) | Lisible par auteur, invités, archivistes, administrateurs |
| Page `withdrawn` (H-02) | Mention visible de ceux qui voyaient la page ; contenu lisible des deux approbateurs seulement (quarantaine) |
| Document scellé | Plus aucune écriture sauf `internal_visibility` (DB-23) |
| Invité révoqué | Perd immédiatement tout accès au document |
| Membre révoqué | Perd immédiatement tout accès à l'organisation ; ses actions passées restent attribuées |
| Contributeur invité | Jamais `page.archive`, `document.seal`, `publication.*` (H-08) |
| Approbations de retrait | Deux personnes distinctes ; une par place (admin, archiviste) ; différentes du demandeur si l'effectif le permet |
| Validation | Un validateur ne valide jamais sa propre contribution (phase 2) ; l'IA ne valide jamais |

---

## 6. Mise en œuvre de l'autorisation (`AccessPolicy`)

### 6.1 Composant unique

`core.security.AccessPolicy` est le **seul** point de décision :

| Méthode | Usage |
|---|---|
| `require(perm, resource)` | Avant toute action sur une ressource chargée ; lève `NotFound` si l'utilisateur ne peut pas **lire** la ressource, `ForbiddenAction` s'il peut la lire mais pas agir (API-02) |
| `filter_query(perm, query)` | Ajoute à une requête SQLAlchemy le prédicat de droits correspondant (jointures `document`, `document_member`, `page.state`, `internal_visibility`) **avant** tout tri, limite ou comptage |
| `can(perm, resource) -> bool` | Calcul de l'objet `can` des réponses (API-04) ; jamais utilisé pour autoriser |
| `holds_role(roles) -> bool` | Après `require`, quand des données désignent le rôle requis (`validation_transition_rule`) ; même règle de second facteur |

Règles de décision (E1.3) :

- La matrice §5.3 est codée en données (`core.security.permissions`) et comparée cellule par cellule à ce tableau par un test : les deux changent dans la même PR.
- Seuls comptent les rôles de la portée du contexte : rôles d'organisation et de document (`guest_contributor`, décidé sur le document) dans une organisation, rôles de plateforme dans le contexte de plateforme. Un rôle de plateforme n'agit jamais dans une organisation (INV-5).
- Une portée qualifiée (`own`, `inv`, `inst`, `agg`…) n'accorde rien tant que le module propriétaire de la ressource n'a pas enregistré sa règle (refus par défaut).
- Second facteur (SEC-01) : un rôle sensible ne compte qu'avec un jeton qui l'atteste. Permission accordée seulement par des rôles sensibles → `403 MFA_REQUIRED` (aussi pour la lecture : la ressource existe pour cet utilisateur). `filter_query` répond `MFA_REQUIRED` dès qu'un rôle sensible bloqué élargirait le résultat, plutôt que de le restreindre en silence. `can` ignore le second facteur : l'interface propose l'action et l'API demande la reconnexion.

Chaque module déclare ses règles dans `policies.py` (fonctions pures du `TenantContext` et de la ressource) et les enregistre au démarrage. **Aucune** vérification de droits n'est écrite dans un endpoint, un dépôt ou une tâche hors de ces règles.

### 6.2 Ordre de vérification dans un service

1. `TenantContext` présent (sinon erreur technique, jamais d'accès par défaut).
2. Chargement de la ressource **au travers de** `filter_query('…read')` (une ressource illisible n'est jamais chargée).
3. `require(perm, resource)` pour l'action.
4. Règles du domaine (état, préconditions).
5. Écriture, journal, outbox.

### 6.3 Tâches asynchrones

Une tâche agit avec l'acteur qui l'a déclenchée (utilisateur) ou un acteur système nommé (`system:publisher`, `system:ingest`). Les acteurs système ont des permissions **explicitement listées** dans `core.security` (ex. `system:publisher` : lecture des pages du périmètre autorisé, écriture de la zone publique) ; ils n'ont jamais « tous les droits ».

### 6.4 Prévention des fuites indirectes (INV-9)

- **Compteurs** : calculés dans la requête filtrée ; pas de compteur exact sur des ensembles larges ; jamais de « 3 résultats masqués ».
- **Recherche** : `ts_headline` et positions calculés seulement sur les lignes autorisées.
- **Suggestions, autocomplétion, liens** (sources renvoyant à une page archivée) : la cible est affichée seulement si elle est lisible ; sinon « source interne non accessible » sans titre 🔷 SEC-03.
- **Erreurs** : jamais de titre ou d'extrait d'une ressource inaccessible dans `detail`.
- **Temps de réponse** : pas de garantie de temps constant en phase 1 ; les requêtes sur ressources inaccessibles empruntent le même chemin (chargement filtré) que les inexistantes.
- **Notifications** : jamais de contenu d'une ressource que le destinataire ne peut pas lire au moment de l'envoi.

---

## 7. Isolation entre organisations

| Niveau | Mécanisme |
|---|---|
| Requête HTTP | `X-Organization-Id` vérifié contre les adhésions ; `TenantContext` obligatoire |
| Transaction | `UnitOfWork` : `SET LOCAL app.current_org_id`, `app.current_user_id` |
| Base | RLS `ENABLE` + `FORCE` sur toute table portant `organization_id` ; `app_rw` sans `BYPASSRLS` ; sans organisation, aucune ligne |
| Stockage | Clés d'objet préfixées par `organization_id` ; KEK par organisation ; URL présignées émises seulement après autorisation |
| Recherche | Index privé dans la base soumise à RLS |
| Plateforme | Contexte `app.platform_scope` **sans** organisation : aucune table de contenu visible ; agrégats via fonctions dédiées (DB-04, DB §15.3) |
| Périmètre personnel | Contexte `app.user_scope` **sans** organisation : l'utilisateur lit ses seules adhésions et leurs rôles (authentification, `/me`, choix de l'organisation active), en lecture seule ; aucune table de contenu (H-25, ADR 0013) |
| Réponses | 404 identique pour « autre organisation » et « inexistant » (test de parité) |

Détails : `DATABASE_DESIGN.md` §4.

---

## 8. Séparation de la zone publique

Propriété : **même un bogue du service public ou du portail ne peut pas exposer un contenu privé**, parce qu'ils n'ont physiquement accès qu'à ce qui est déjà publié (INV-3).

| Contrôle | Mise en œuvre | Vérification |
|---|---|---|
| Base distincte | `kimoko_public`, rôles `public_reader` / `publisher_writer` sans droit sur `kimoko_private` | `test_database_separation.py` |
| Stockage distinct | Bucket `public`, clés MinIO distinctes ; `public-api` sans clé des buckets privés | Test de configuration |
| Code distinct | `public_api/` n'importe pas `kimoko.modules.*` | import-linter |
| Configuration | `public-api` ne reçoit aucune variable privée | `test_compose_isolation.py` |
| Écrivain unique | Seul `worker-publisher` a les identifiants d'écriture publics | Test de configuration + `check_module_boundaries.py` |
| Copie générée | La copie publique est produite à part : blocs autorisés seulement, métadonnées cachées retirées, HTML assaini, texte filtré par bloc | Contrôles `scope.exact`, `hidden_metadata.strip` + canaris |
| Identifiants | Aucun identifiant de page privée dans la zone publique (`pub.page.id = publication_page.id`) | Test canari sur les identifiants |
| Seule entrée publique | `pub.incoming_report` en insertion seule (ARCH-07) | `test_grants.py` |
| Portail | N'appelle que `/public/v1` ; pas de client privé | ESLint |

---

## 9. Chiffrement et gestion des clés

### 9.1 En transit

- TLS 1.2 minimum (1.3 privilégié) sur le proxy ; HSTS (`max-age=31536000; includeSubDomains`) ; certificats automatiques (Caddy).
- En production, TLS aussi entre services sur le réseau interne pour PostgreSQL, MinIO, OpenBao et Keycloak 🔷 SEC-04.
- URL présignées en HTTPS uniquement.

### 9.2 Au repos

| Donnée | Protection |
|---|---|
| Disques de l'hôte | Chiffrement intégral (LUKS ou équivalent de l'hébergeur) |
| Fichiers privés `working`, `derivatives` | Chiffrement d'enveloppe par **DEK d'organisation** (AES-256-GCM) |
| Fichiers `archive` | Chiffrement d'enveloppe par **DEK de page** (AES-256-GCM, segments de 64 Kio) |
| Colonnes sensibles (`consent.subject_label_enc`, `publication_report.reporter_contact_enc`) | Chiffrement applicatif par DEK d'organisation (DB-13) |
| Sauvegardes PostgreSQL et MinIO hors site | Chiffrées (pgBackRest, restic) avec des clés distinctes des clés applicatives |
| Bucket `public` | Non chiffré (contenu public) ; intégrité par empreinte |

### 9.3 Hiérarchie des clés

```mermaid
flowchart TB
  UNSEAL[Clés de descellement OpenBao<br/>Shamir 2 sur 3, trois personnes]
  ROOT[OpenBao — moteur transit]
  KEKO[KEK par organisation<br/>transit/keys/org-ID, versionnée]
  DEKO[DEK d'organisation<br/>working, derivatives, colonnes sensibles]
  DEKP[DEK par page archivée<br/>page_key.wrapped_dek]
  UNSEAL --> ROOT --> KEKO
  KEKO -- enveloppe --> DEKO
  KEKO -- enveloppe --> DEKP
```

| Règle | Détail |
|---|---|
| Génération | DEK générées par OpenBao (`transit/datakey`) ; seule la forme enveloppée est stockée |
| Déchiffrement | `unwrap` à la demande, DEK en mémoire le temps de l'opération, jamais journalisée ni écrite sur disque |
| Rotation des KEK | Annuelle ; les DEK existantes restent valides grâce à `kek_ref` versionné ; réenveloppement progressif optionnel |
| Effacement cryptographique (H-02) | Suppression de `page_key.wrapped_dek` (+ version de clé si nécessaire), `PAGE_CRYPTO_SHREDDED` ; motif légal ou données personnelles seulement (DB-15) ; **irréversible**. Réalisation (E12.4c, ADR 0091) : `storage.on_page_withdrawn` après le commit du retrait, refusé par la base hors d'une page `withdrawn` dont la demande exécutée porte `crypto_shred` (`trg_page_key_shred_allowed`, propriétaire compris) ; puis `ingestion.on_page_crypto_shredded` supprime texte reconnu et dérivés (`PAGE_DERIVATIVES_ERASED`, décision A) ; la quarantaine se ferme (`content_erased`). Le texte saisi des blocs (`text_plain`, `caption`, `text_content`) est vidé dans la même transaction (option 2, décision de Gael du 28/12/2026) : **seule exception à INV-1**, que `trg_a_block_immutable` n'accepte que pour une page `withdrawn` à clé effacée, propriétaire compris ; le scellé n'est pas touché et le journal ne porte que des nombres (`blocks`). **Limites** : les sauvegardes gardent l'ancienne clé enveloppée jusqu'à leur expiration (runbook `effacement-cryptographique.md`). |
| Pilote | `LocalKeyProvider` accepté (clé maître dans un fichier protégé, monté en secret) derrière la même interface ; passage à OpenBao avant la mise en production réelle 🔷 SEC-05 |
| Format | Conteneur `KMKE` v1 (AES-256-GCM par segments de 64 Kio, nonce `préfixe|compteur|dernier`, AAD = en-tête + clé d'objet) : `docs/storage-format.md` (E3.2) |
| Sauvegarde | Configuration OpenBao sauvegardée chiffrée ; clés de descellement réparties entre trois personnes désignées (2 sur 3 requises) ; procédure dans `docs/runbooks/` |
| Accès | Seuls `api` et les workers ont un jeton OpenBao, limité aux opérations `datakey`, `decrypt` sur les clés d'organisation ; `public-api` n'en a aucun |

### 9.4 Empreintes

SHA-256 calculé **sur le clair** (c'est ce qui fait foi et ce qui est exporté). Un chiffrement ou un rechiffrement ne change jamais une empreinte de scellement.

---

## 10. Intégrité et preuve

| Mécanisme | Ce qu'il garantit |
|---|---|
| Triggers d'immutabilité + `REVOKE` | Aucune modification d'une page archivée par l'application, même par erreur (INV-1) |
| Object Lock (mode governance, rétention illimitée) sur `archive` | Aucun écrasement ni suppression d'objet scellé ; l'API n'a pas `s3:BypassGovernanceRetention` |
| Adressage par contenu | Une clé d'objet = une empreinte ; jamais d'écrasement |
| Manifeste canonique (RFC 8785) + `sealed_hash` | Preuve de ce qui a été scellé, vérifiable hors plateforme |
| Vérification d'intégrité (`storage.fixity_sweep`) | 100 % des objets `archive`, sur chaque copie, au moins tous les 30 jours ; échec → alerte, journal, restauration. E13.2a (ADR 0092) : copie principale et réplique ; la réplique est lue par `svc-fixity-reader` (`s3:GetObject` seul), jamais par `svc-private` ; l'alerte (notification `fixity_failed` aux `org_admin` et `archivist`, ligne `error` du journal technique) ne porte que des identifiants et le nom de la copie |
| Journal chaîné | Toute altération d'une entrée casse la chaîne (§11) |
| Ancrage (phase 2, H-17) | Empreinte quotidienne de la dernière entrée horodatée par une autorité RFC 3161 |
| Export autonome | BagIt + manifestes + `verify_export.py` sans dépendance à la plateforme |
| Trois copies ✅ | Principale, réplique de site, copie hors site chiffrée |

Seul mode de destruction : l'effacement cryptographique (§9.3). Seule suppression d'objet dans `archive` : objets **jamais référencés** depuis plus de 24 h, par un compte de service dédié (`storage.orphan_sweep`).

---

## 11. Journal d'audit

| Règle | Détail |
|---|---|
| Couverture | Toute opération métier (catalogue `DOMAIN_MODEL.md` §12), dans la **même transaction** |
| Lectures journalisées | Accès à un **original** privé (`FILE_ACCESSED`), lecture d'une page en quarantaine (`PAGE_QUARANTINE_READ`, E12.4b3), téléchargement d'un export (`FILE_ACCESSED`, rôle `export_package`, E13.4b) |
| Contenu | Identifiants, codes, états, acteur et rôle, horodatage ; **jamais** de titre, texte, nom de personne concernée, extrait, contenu de fichier, jeton ou secret |
| Intégrité | Chaîne par organisation + chaîne `platform` ; `seq` sans trou ; verrou consultatif ; `prev_hash` / `entry_hash` |
| Ajout seul | `REVOKE UPDATE, DELETE, TRUNCATE` + trigger |
| Vérification | Quotidienne (`audit.verify_chain`) + à la demande (`/audit:verify`) ; rupture → alerte de sévérité critique et incident (§19) |
| Accès | Voir matrice (`audit.read`) ; la supervision centrale ne voit que des agrégats : `GET /platform/anomalies` (grant `aggregate`, `central_supervisor`) et `GET /platform/metrics` (`platform.metrics.read`, deux rôles de plateforme), des nombres par organisation calculés par les fonctions `SECURITY DEFINER` de DB-25, chacune sous la RLS de l'organisation comptée, jamais un contenu ni un identifiant de contenu (E13.5b, ADR 0094) |
| Fin de vie d'une publication | `PUBLICATION_WITHDRAWN` et `PUBLICATION_EXPIRED` (catalogue `DOMAIN_MODEL.md` §12) : `request_id`, `document_id`, `from_state`, `to_state`, puis `reason_length` (retrait) ou `expires_at` (expiration, acteur système `system:publication-expiry`). Le motif d'un retrait est dans `publication_history.details.reason` (base privée), jamais dans le journal (E12.1a, ADR 0083) ; `GET /publications/{id}/history` ne le rend qu'aux personnes qui ont `publication.authorize` sur le document, les autres lecteurs voient l'évènement sans motif (E12.1c1, ADR 0085). `PUBLICATION_SUSPENDED` (`request_id`, `document_id`, `from_state`, `to_state`, `reason_length`, jamais le texte) et `PUBLICATION_RESUMED` (mêmes champs sans motif, DOM-11) ; `publication.suspend` : `org_admin` seul en E12.1b, `platform_operator` par `/platform/publications/{id}/suspend|resume` (E12.1b, ADR 0084 ; E13.5c, ADR 0095 : même entrée dans la chaîne de l'organisation, acteur l'exploitant, rôle `platform_operator`, `details.via = "platform"`). `PUBLICATION_PAGE_REMOVED` (acteur système `system:consent-revocation`) : `request_id`, `state`, `files`, `page_id`, `number`, `cause`, `consent_id` ; ni motif ni personne (E12.3, ADR 0087) Après un retrait exceptionnel (acteur `system:page-withdrawal`) : `cause` = `page_withdrawn` et `withdrawal_id` à la place de `consent_id`, jamais la mention ni le motif (E12.4b2, ADR 0090) |
| Modification d'une publication | `PUBLICATION_UPDATED` (catalogue `DOMAIN_MODEL.md` §12) : `request_id`, `document_id`, `state`, `fields` (noms triés des champs modifiés parmi `expires_at`, `download_terms`, `include_future_pages`) et, si l'échéance a changé, `expires_at` (nouvelle date ISO ou `null`), jamais les autres valeurs ni de contenu documentaire ; rien n'est écrit si aucune valeur ne change ; `publication.authorize` sur le document, sinon `404` (E12.1c2, ADR 0085) |
| Signalement d'un visiteur | `PUBLICATION_REPORTED` (acteur système `system:publication-reports`, objet `publication_report`) : `publication_id`, `report_id`, `reason`, `public_page_number`, `has_message`, `has_contact` ; ni le message ni le contact, qui ne figurent pas non plus dans l'historique ni dans la notification `publication_reported` des `org_admin` (E12.2a, ADR 0086) |
| Traitement d'un signalement | `PUBLICATION_REPORT_HANDLED` (l'`org_admin`, objet `publication_report`) : `publication_id`, `reason` (motif choisi par le visiteur), `action` (`none`, `suspend`, `withdraw`), `resolution_length` ; jamais le message, le contact ni le texte de la résolution. Le contact est effacé dans la même transaction (SEC-16) ; une suspension ou un retrait décidé ici est journalisé en plus comme par `POST /publications/{id}/suspend` ou `/withdraw` (E12.2b, ADR 0086) |
| Export d'un document | `EXPORT_CREATED` (le demandeur, objet `document_export`) : `document_id` ; `EXPORT_FAILED` (même objet) : `document_id`, `error_code` ; `EXPORT_EXPIRED` (acteur `system:export-expiry`) : `document_id`, `expires_at` ; `EXPORT_REVOKED` (acteur `system:export-revocation`) : `document_id`, `page_id`, `withdrawal_id`, jamais le motif ni la mention ; une demande abandonnée est un `EXPORT_FAILED` de `system:export-expiry` (`EXPORT_TIMED_OUT`). Ces entrées valent trace de la suppression du paquet de `working` ; jamais de titre, de chemin ni d'empreinte de contenu (E13.4b, ADR 0093) |
| Conservation | Illimitée (pas de purge) |
| Séparation | Distinct des journaux techniques (Loki, 30 jours) |

Journaux techniques : JSON structuré (`structlog`), identifiant de corrélation, **filtre** dans `core.observability` qui supprime les champs interdits (`text`, `content`, `title`, `subject_label`, `email`, `authorization`, `token`…) et refuse en test tout événement qui en contiendrait 🔷 SEC-06. Pas de corps de requête ni de réponse dans les journaux. Les adresses IP sont conservées 30 jours au plus.

---

## 12. Fichiers et traitements documentaires

### 12.1 Chaîne de vérification d'un téléversement

1. Annonce (`POST /uploads`) : taille, type annoncé, empreinte annoncée, usage ; refus immédiat si type non autorisé pour l'usage ou taille excessive.
2. Envoi direct vers MinIO (`working`) par URL présignées multipart (5 Mio par part, reprise possible).
3. Vérification serveur (`ingestion.scan_upload`, conteneur isolé) : taille réelle, **empreinte calculée = annoncée**, type réel par *magic bytes* (`python-magic`), cohérence extension / type, antivirus ClamAV (`INSTREAM`).
4. Résultat `clean` seulement si **tout** réussit ; sinon `infected`, `hash_mismatch` ou `rejected_type`, journalisé, fichier inutilisable.
5. Un fichier non `clean` ne peut être référencé nulle part (contrôle applicatif + trigger).

### 12.2 Types autorisés (phase 1)

| Usage | Types (réels) | Taille max. par défaut |
|---|---|---|
| Bloc image | `image/jpeg`, `image/png`, `image/tiff`, `image/webp` | 200 Mio |
| Bloc PDF | `application/pdf` | 500 Mio |
| Bloc audio | `audio/wav`, `audio/flac`, `audio/mpeg`, `audio/ogg`, `audio/webm`, `audio/mp4` | 200 Mio (audio court ✅) |
| Import | Formats bureautiques OOXML et ODF (`docx`, `xlsx`, `pptx`, `odt`, `ods`, `odp`), anciens formats Office (`doc`, `xls`, `ppt`), PDF, images ci-dessus, `application/zip` d'images | 100 Mio (bureautique), 500 Mio (PDF), 1 Gio (ZIP) |
| Preuve de consentement | `application/pdf`, `image/jpeg`, `image/png` | 50 Mio |

Refusés : exécutables, scripts, HTML, SVG (risque de script) 🔷 SEC-07, vidéo (phase 1 ✅), HEIC (la capture navigateur fournit du JPEG) 🔷 SEC-08, archives autres que ZIP, documents chiffrés par mot de passe.

### 12.3 Archives ZIP

Au plus 1 000 entrées, 2 Gio décompressés, taux de compression ≤ 100, aucune archive imbriquée, aucun chemin absolu ou contenant `..`, aucun lien symbolique ; seules les images autorisées sont prises en compte, le reste fait échouer l'import 🔷 SEC-09.

### 12.4 Isolement des traitements

Les conversions (LibreOffice, OCRmyPDF/Ghostscript, Tesseract, ffmpeg, faster-whisper, WeasyPrint hors aperçu) s'exécutent dans `worker-ingest` :

- **aucun réseau sortant** (réseau Docker interne sans passerelle) ;
- utilisateur non root, système de fichiers en lecture seule hors répertoire de travail temporaire ;
- limites CPU, mémoire, durée par traitement ; processus tué au-delà ;
- répertoire temporaire unique par tâche, effacé à la fin ;
- profil LibreOffice sans macros (exécution des macros désactivée) ; WeasyPrint sans accès réseau (résolveur d'URL qui refuse tout schéma autre que les ressources locales du gabarit) ;
- versions exactes des outils enregistrées (`conversion_engine`, `engine_version`).

L'aperçu WeasyPrint de l'API (pool de processus) n'accède qu'aux fichiers déjà `clean` de la page et au gabarit embarqué, sans réseau. veraPDF valide dans l'API le seul PDF ainsi produit (ADR 0029).

### 12.5 Distribution des fichiers privés

Jamais par chemin statique : lien signé de 60 s (les objets privés étant chiffrés, l'API déchiffre en flux : ADR 0022 ; une URL présignée **GET** ne sert que le bucket `public`), `Content-Disposition: attachment` pour les originaux (sauf images et PDF affichés en ligne dans la visionneuse avec `Content-Security-Policy: sandbox` sur la réponse de l'objet), `X-Content-Type-Options: nosniff`, type MIME réel 🔷 SEC-10.

### 12.6 Nettoyage pour la publication

La copie publique est **régénérée** : métadonnées EXIF/XMP/IPTC, propriétés de document, commentaires, annotations, pièces jointes (sauf autorisées), JavaScript, actions et formulaires PDF retirés (exiftool, mat2, qpdf) ; vérifié par `hidden_metadata.strip` et `security.formats`.

---

## 13. Sécurité applicative

### 13.1 Entrées

- Validation Pydantic stricte (`extra="forbid"`, longueurs maximales, formats, énumérations).
- Taille de corps JSON limitée (1 Mio) ; profondeur JSON limitée (contenu ProseMirror : 64 niveaux, 10 000 nœuds) 🔷 SEC-11.
- Contenu ProseMirror validé contre un **schéma de nœuds et de marques autorisés** côté serveur ; `text_plain` recalculé par le serveur, jamais accepté du client. Schéma (E4.4) : nœuds `doc`, `paragraph`, `text`, `heading` (niveau 1 à 6), `blockquote`, `bulletList`, `orderedList`, `listItem`, `codeBlock`, `horizontalRule`, `hardBreak` ; marques `bold`, `italic`, `strike`, `underline`, `code`, `link` (`href` en `http`, `https` ou `mailto`). Tout nœud, marque ou attribut hors de cette liste est **refusé** (`422`), jamais retiré en silence.
- URL de sources : schémas `http`/`https` seulement ; **jamais récupérées** par le serveur (pas de risque SSRF) 🔷 SEC-12.

### 13.2 Sorties

- JSON uniquement côté API ; aucune page HTML rendue par l'API privée.
- HTML public (`pub.block.text_html`) produit par le publisher à partir de ProseMirror avec une **liste blanche** de balises et d'attributs, liens en `rel="noopener noreferrer nofollow"`.
- La PWA rend le contenu riche via TipTap (pas de `dangerouslySetInnerHTML` sur du contenu utilisateur) ; le portail rend le HTML assaini côté serveur.
- Extraits de recherche : seulement la balise `<mark>`.

### 13.3 Injection

- SQL : ORM ou SQL **paramétré** uniquement (`repositories/`) ; aucune concaténation ; les noms de tri passent par une liste blanche.
- Commandes système : appels aux outils de conversion avec listes d'arguments (jamais de shell), noms de fichiers générés par l'application.
- Gabarits : Jinja2 avec échappement automatique pour le gabarit de page.

### 13.4 En-têtes HTTP (posés par le proxy)

| En-tête | Valeur (PWA et portail) |
|---|---|
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob: <stockage>; media-src 'self' blob: <stockage>; connect-src 'self' <keycloak>; frame-ancestors 'none'; base-uri 'self'; form-action 'self' <keycloak>; object-src 'none'` (nonces pour Next.js si nécessaire) |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | `camera=(self), microphone=(self), geolocation=()` pour la PWA (capture terrain) ; tout désactivé pour le portail |
| `Cross-Origin-Opener-Policy` | `same-origin` |
| `Cache-Control` | `no-store` sur l'API privée |

### 13.5 CORS et CSRF

API privée : origine de la PWA uniquement ; authentification par en-tête `Authorization` (pas de cookie) → pas de CSRF. API publique : `GET` ouverts ; `POST /reports` limité à l'origine du portail + jeton anti-robot (API-18). Réalisation (E12.2a, ADR 0086) : CORS par chemin (`POST` accepté sur `/public/v1/reports` seulement, pour la seule origine du portail ; `GET` ouverts ailleurs), et en-tête `Origin` égal à l'origine de `KIMOKO_PUBLIC_URL` ; jeton de `GET /reports/challenge` signé HMAC-SHA256 par une clé propre à `public-api` (`REPORT_CHALLENGE_KEY_FILE`, montée dans ce seul conteneur), valable de 3 s à 30 min, à usage unique ; tout refus donne `400 REPORT_CHALLENGE_INVALID` sans écriture. Jeton accepté : toujours `202`, même pour une publication inconnue, retirée ou une page non publiée (INV-9). Le contact est scellé par la clé de l'organisation à la relève (DB-13) ; il reste illisible pour `public_reader` jusque-là.

### 13.6 Identifiants et énumération

UUIDv7 non devinables pour l'API privée ; slugs et numéros pour l'API publique (contenu public par nature). Un UUIDv7 révèle son horodatage de création : accepté (aucune donnée sensible) 🔷 SEC-13.

### 13.7 Disponibilité

Limitation de débit (API §10.4), cache du portail, délais d'attente sur toutes les dépendances, files de tâches bornées, pages publiques légères (< 300 Ko hors image), services public et privé séparés (une surcharge du portail n'affecte pas l'archivage).

### 13.8 Dépendances et chaîne d'approvisionnement

- Verrous de dépendances (`uv.lock`, `pnpm-lock.yaml`) commités ; installation reproductible.
- `pip-audit`, `pnpm audit` et Trivy (images) en CI ; vulnérabilité critique ou élevée exploitable → blocage de la fusion.
- Images de base minimales, épinglées par empreinte ; reconstruites au moins mensuellement.
- Aucune dépendance ajoutée sans licence open source compatible et justification (`CLAUDE.md` §5).
- Pas de téléchargement de modèles ou de ressources à l'exécution : modèles OCR / Whisper embarqués dans l'image `-ingest`.

### 13.9 Secrets

Jamais dans le dépôt, les images, les journaux ou les messages d'erreur. Fichiers montés (`*_FILE`) ; `.env.example` avec valeurs factices ; rotation documentée ; détection de secrets en pre-commit et en CI (gitleaks) 🔷 SEC-14. Détails : `DEPLOYMENT.md`.

---

## 14. Données personnelles, consentements, savoirs communautaires

### 14.1 Principes

- **Minimisation** : seules les données nécessaires sont collectées (comptes : nom affiché, e-mail, ORCID facultatif ; personnes concernées : libellé chiffré).
- **Consentement réglé avant l'archivage** ✅ : une page archivée est définitive et peut devenir publique.
- **Principes CARE** pour les savoirs communautaires (bénéfice collectif, autorité de contrôle, responsabilité, éthique) : preuve obligatoire (`community_fpic`), étiquettes Local Contexts possibles, sacré jamais publié.
- **Fiches de personnes vivantes privées par défaut** ✅ (phase 2).
- **Registre des traitements** par organisation (`processing_register`), exportable (JSON de `GET /admin/processing-register`). Lecture et remplacement réservés à `org_admin` avec second facteur (`processing_register.manage`) ; le journal `PROCESSING_REGISTER_UPDATED` ne contient que des nombres (E13.5a, ADR 0096).
- **E-mails sortants** (E2.6b, DEP-06) : envoyés seulement par `worker-default` via le relais SMTP, en texte brut, sans pièce jointe ni contenu documentaire : le titre d'un type de notification dans la langue du membre et un lien vers l'application, qui relit l'objet avec les droits du lecteur (INV-4, INV-9). L'adresse n'apparaît dans aucun journal (SEC-06). Une organisation choisit par type de notification ce qui part par e-mail (🟡 H-31, ADR 0020).

### 14.2 Sensibilité et contrôles

Voir `DOMAIN_MODEL.md` §8.3. Résumé de sécurité :

| Sensibilité | Archivage | Publication |
|---|---|---|
| `personal_data` | libre | `privacy.pii` (bloquant si confiance élevée, sinon `uncertain`) |
| `identifiable_person` | consentement requis | consentement `archive_and_publish` valide |
| `community_knowledge` | consentement + preuve | consentement `archive_and_publish` + preuve |
| `restricted` | libre | **jamais** |
| `sacred` | à la demande de la communauté seulement | **jamais** (rejet définitif) |

### 14.3 Droits des personnes et immutabilité

| Demande | Traitement |
|---|---|
| Accès | Export des données du compte ; recherche des mentions dans les fonds par l'organisation responsable |
| Rectification | Brouillon : modification ; page archivée : **erratum** (R3) ; données de compte : modification |
| Opposition à la publication | Retrait de la publication (la page archivée reste privée) ; révocation du consentement → retrait automatique |
| Effacement | Brouillon : suppression (avec ses consentements, ADR 0026) ; page archivée : **retrait exceptionnel** (H-02, double validation) avec effacement cryptographique si l'obligation légale l'impose ; compte : désactivation et pseudonymisation du nom affiché dans l'interface (l'identifiant reste dans le journal) 🔷 SEC-15 |
| Révocation d'un consentement | `ConsentRevoked` → retrait de la page concernée de toutes ses publications (toute la page, même pour un consentement de bloc ; publication retirée si plus aucune page ; E12.3, ADR 0087) ; la page archivée n'est pas modifiée |

### 14.4 Conservation

| Donnée | Durée |
|---|---|
| Pages archivées, sceaux, journal | Illimitée (archive) |
| Brouillons | Jusqu'à suppression par l'auteur |
| Originaux d'import rejetés | 30 jours dans `working` |
| Journaux techniques, adresses IP | 30 jours |
| Signalements traités | 3 ans, contact chiffré effacé après traitement 🔷 SEC-16 |
| Clés d'idempotence, notifications lues | 7 jours / 180 jours |

---

## 15. Publication et modération

- **Le droit de publier est distinct du droit de lire** ; l'auteur autorise dans le cadre de son organisation ✅ avec une **déclaration de responsabilité** versionnée.
- Les contrôles automatiques ne remplacent pas la responsabilité de celui qui autorise ✅ ; ils sont **bloquants** pour l'intégrité, le périmètre, la sécurité, les métadonnées cachées, l'identification et les consentements.
- `uncertain`, `error`, `skipped` ≠ succès (INV-11) ; lever un `uncertain` exige une personne habilitée, une raison et une trace.
- Contrôles de rejet définitif : virus, contenu sacré ou réservé.
- Une règle globale bloquante ne peut pas être désactivée par une organisation (API-12).
- **Modération** (H-12) : signalement public → file de l'organisation émettrice ; l'`org_admin` traite ; l'exploitant peut **suspendre** une publication en ne voyant que ses métadonnées publiques.
- Retrait et expiration : suppression de la copie publique (H-23), purge du cache, OAI `deleted` ; la page archivée n'est pas touchée. Les clés du bucket `public` ne portent que des identifiants publics, et la purge reste journalisée tant qu'aucun cache n'est déployé (ADR 0071).

---

## 16. Application hors connexion (PWA)

| Risque | Mesure |
|---|---|
| Lecture des brouillons sur un appareil perdu | Les données locales (Dexie) ne contiennent que les **brouillons et fichiers capturés** de l'utilisateur, jamais de pages d'autrui ni d'originaux d'archive ; purge complète à la déconnexion ; durée de conservation locale des éléments synchronisés : 7 jours 🔷 SEC-17 |
| Vol de session | Jetons courts en mémoire ; révocation des sessions par l'utilisateur ou l'administrateur (procédure « appareil perdu ») |
| Rejeu ou doublons à la synchronisation | `Idempotency-Key` par lot et `op_id` par opération |
| Action irréversible hors ligne | Impossible : désactivée dans l'interface, refusée par l'API (`OFFLINE_IRREVERSIBLE_FORBIDDEN`) |
| Contenu local altéré | Le serveur revalide tout (schéma ProseMirror, fichiers vérifiés comme tout téléversement) |
| Cache du service worker | Ne met en cache que l'application et les brouillons ; jamais les réponses de l'API privée contenant des pages archivées d'autrui |

Chiffrement local des brouillons (WebCrypto) : non retenu en phase 1 (la clé serait sur le même appareil) ; le chiffrement de l'appareil est recommandé dans la documentation utilisateur.

---

## 17. IA (phase 2, règles fixées dès maintenant)

| Règle | Mise en œuvre |
|---|---|
| Une seule voie vers un modèle | `AiGateway` ; aucun appel direct à un fournisseur depuis un autre module (contrat d'import) |
| Droits avant envoi (R21) | `AiGateway` n'accepte que des `AuthorizedPassage`, constructibles seulement par la fonction d'accès de `knowledge` après filtrage des droits |
| Fournisseur distant | Désactivé par défaut (`ai.allow_remote_provider = false`) ; activation journalisée par l'`org_admin` ; contrat sans réutilisation des données pour l'entraînement |
| Idées confidentielles (brevet) | Jamais envoyées à un fournisseur distant |
| Sorties | `origin='ai'`, `validation_level='proposed'` ; citations vérifiées ; « Non sourcé » ; références inventées supprimées et signalées |
| Traçabilité | `ai_trace` (modèle, version, gabarit, identifiants de passages, empreinte des entrées) + `AI_CALL` au journal (sans texte) |
| Injection de prompt | Les passages sont des **données** délimitées dans le gabarit ; la sortie est un JSON validé par schéma ; aucune action n'est déclenchée par le contenu d'une réponse |
| Quotas | Par organisation et par compte (visiteurs, H-05) |
| Test | Faux fournisseur qui enregistre les requêtes : aucun canari non autorisé dans les charges utiles |

---

## 18. Sécurité d'exploitation

| Domaine | Règle |
|---|---|
| Accès administrateur aux serveurs | Comptes nominatifs, clés SSH, MFA sur le bastion ou le VPN, journalisation des sessions ; aucun accès direct à la base de production avec `app_owner` hors procédure de migration |
| Séparation des tâches | L'exploitant technique gère l'infrastructure sans accès applicatif aux contenus ; l'accès à la base de production en lecture est une procédure exceptionnelle journalisée 🔷 SEC-18 |
| Réseaux | Réseaux Docker `edge`, `private`, `public` ; `worker-ingest` sans sortie ; seuls le proxy et Keycloak sont exposés |
| Conteneurs | Non root, systèmes de fichiers en lecture seule quand possible, capacités Linux retirées, limites de ressources |
| Sauvegardes | Chiffrées, testées par une restauration mensuelle en staging, une copie hors site (`DEPLOYMENT.md`) |
| Clés | Cérémonie d'initialisation OpenBao documentée, trois porteurs, rotation annuelle |
| Mises à jour | Correctifs de sécurité appliqués sous 7 jours (critiques sous 48 h) |
| Environnements | Aucune donnée réelle en `dev`, `test` ou `staging` sans anonymisation validée |

Détails : `DEPLOYMENT.md`.

---

## 19. Gestion des incidents

| Incident | Détection | Réponse immédiate |
|---|---|---|
| Rupture de la chaîne d'audit | `audit.verify_chain`, alerte critique | Gel des opérations sensibles de l'organisation (archivage, publication), analyse, runbook « incident d'intégrité » |
| Échec d'intégrité d'un objet archivé | `fixity_sweep`, `FixityFailed` | Restauration depuis une copie saine, vérification des autres copies, rapport |
| Fuite suspectée vers le public | Canari de production 🔷 SEC-19, signalement | Suspension des publications concernées, régénération de la base publique (`publisher rebuild`, ADR 0073 : journal `PUBLIC_ZONE_REBUILT`, objets orphelins du bucket `public` supprimés), analyse |
| Compromission de compte | Alerte Keycloak, signalement | Désactivation, révocation des sessions, revue du journal de l'utilisateur |
| Vulnérabilité critique d'une dépendance | CI, veille | Correctif sous 48 h, sinon atténuation documentée |
| Perte de clé | — | Procédure de descellement 2 sur 3 ; restauration de la configuration OpenBao |

Toute réponse à incident est journalisée ; les incidents touchant des données personnelles suivent l'obligation de notification applicable dans le pays d'hébergement. Runbooks : `docs/runbooks/`.

🔷 **SEC-19** — Une **organisation canari** non visible (créée par `bootstrap` en production) contient un document privé avec des chaînes canari ; une sonde quotidienne interroge l'API publique et OAI-PMH et alerte si une chaîne apparaît.

État : l'organisation canari est éprouvée hors production dès E11.8 (`kimoko bootstrap-canary`, acceptée en `dev` et `staging`, ADR 0082) ; la production et la sonde quotidienne arrivent en E15.6.

---

## 20. Tests et vérifications de sécurité

| Test | Emplacement / outil | Fréquence |
|---|---|---|
| Invariants INV-1 à INV-12 (API **et** SQL direct) | `tests/invariants/` | Chaque PR |
| Canaris anti-fuite : API publique (toutes routes, OAI, citations), base publique (toutes colonnes), bucket public (contenu et métadonnées des fichiers), recherche d'une autre organisation, brouillons d'autrui, compteurs, notifications ; (ph. 2) charges utiles IA, fiches, alertes | `tests/security/` (organisation canari et zone publique : `tests/security/test_canary_leak.py`, E11.8b) | Chaque PR |
| Isolation RLS, couverture RLS, droits, séparation des bases | `tests/security/` (`DATABASE_DESIGN.md` §22) | Chaque PR |
| Matrice des permissions : un test paramétré par cellule de §5.3 (autorisé → succès, interdit → 404 ou 403 selon API-02) | `tests/security/test_permission_matrix.py` | Chaque PR |
| Parité 404 | `test_not_found_parity.py` | Chaque PR |
| Isolation des conteneurs et des variables | `test_compose_isolation.py` | Chaque PR |
| Fichiers piégés (EICAR, PDF avec JavaScript, bombe ZIP, chemin `..`, type falsifié, EXIF GPS) | `tests/integration/ingestion/`, `publication/` | Chaque PR |
| Journaux sans contenu (filtre `core.observability`) | `tests/security/test_log_redaction.py` | Chaque PR |
| Dépendances et images | pip-audit, pnpm audit, Trivy, gitleaks | Chaque PR + quotidien |
| Analyse dynamique | OWASP ZAP baseline sur staging | Hebdomadaire |
| Revue OWASP ASVS niveau 2 | Revue manuelle (E15.2) | Avant la mise en production du pilote, puis annuelle |
| Test d'intrusion | Prestataire ou équipe indépendante | Avant ouverture publique du portail |
| Restauration | Staging | Mensuelle |

**Un test de sécurité ou d'invariant ne se modifie jamais pour le faire passer** (`CLAUDE.md` §11).

---

## 21. Conformité et référentiels

| Référentiel | Usage |
|---|---|
| OWASP ASVS 4.x niveau 2 | Exigences de sécurité applicative ; revue avant production |
| OWASP Top 10 | Couverture par §12–13 |
| Réglementation de protection des données (type RGPD) et loi du pays d'hébergement | Registre, droits des personnes, notification d'incident, hébergement dans le pays ✅ |
| Principes CARE, étiquettes Local Contexts | Savoirs communautaires |
| OAIS, PREMIS, BagIt | Archivage pérenne, export |
| CoreTrustSeal | Préparation à terme (après le pilote) |
| RGAA / WCAG 2.1 AA | Accessibilité (portail et PWA) |

---

## 22. Précisions SEC-xx

À reporter dans un ADR (`docs/adr/`) au moment de l'epic concerné.

| ID | Précision | Raison |
|---|---|---|
| SEC-01 | MFA vérifié par l'application (`acr`/`amr`) pour les rôles sensibles ; `403 MFA_REQUIRED` | Un rôle sensible ne doit pas être exercé sans second facteur, même si Keycloak est mal configuré |
| SEC-02 | Documents `restricted` lisibles par auteur, invités, archivistes, administrateurs | H-21 citait « auteur + invités + archivistes » ; l'administrateur gère les cas exceptionnels de l'organisation |
| SEC-03 | Source interne non lisible affichée sans titre | Éviter la fuite par les renvois de sources |
| SEC-04 | TLS interne en production | Défense en profondeur sur le réseau de l'hôte |
| SEC-05 | `LocalKeyProvider` seulement en développement et au tout début du pilote ; OpenBao avant données réelles | Effacement cryptographique et rotation fiables |
| SEC-06 | Filtre de journalisation qui supprime les champs interdits et test qui l'impose | Aucun contenu dans les journaux techniques |
| SEC-07 | SVG refusé | Peut contenir du script |
| SEC-08 | HEIC refusé en phase 1 | Format non pérenne ; la capture navigateur produit du JPEG |
| SEC-09 | Limites des archives ZIP | Bombes et traversée de chemins |
| SEC-10 | Fichiers servis avec type réel, `nosniff`, `sandbox` pour l'affichage en ligne | Empêcher l'exécution de contenu actif |
| SEC-11 | Limites de taille et de profondeur du contenu ProseMirror | Déni de service par contenu pathologique |
| SEC-12 | Les URL de sources ne sont jamais récupérées par le serveur | Pas de SSRF |
| SEC-13 | Horodatage visible dans les UUIDv7 accepté | Pas de donnée sensible ; bénéfice d'indexation |
| SEC-14 | Détection de secrets (gitleaks) en pre-commit et CI | Aucun secret commité |
| SEC-15 | Désactivation de compte avec pseudonymisation du nom affiché ; identifiant conservé dans le journal | Concilier droit à l'effacement et journal immuable |
| SEC-16 | Contact des signalements effacé après traitement, signalement conservé 3 ans | Minimisation ; contact effacé au traitement depuis E12.2b (`POST /publication-reports/{id}/resolve`) ; purge à 3 ans non réalisée (`app_rw` n'a pas `DELETE`), reportée en E13 ou E15 (ADR 0086) |
| SEC-17 | Purge locale à la déconnexion, éléments synchronisés conservés 7 jours sur l'appareil | Limiter l'exposition en cas de perte |
| SEC-18 | Accès à la base de production : procédure exceptionnelle journalisée | L'administration centrale n'a aucun accès implicite ✅ |
| SEC-19 | Organisation canari et sonde quotidienne en production | Détection d'une fuite vers le public |
