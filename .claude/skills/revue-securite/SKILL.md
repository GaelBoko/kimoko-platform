---
name: revue-securite
description: Faire la revue de sécurité d'un changement Kimoko qui touche droits, isolation entre organisations, zone publique, fichiers, chiffrement, journaux, données personnelles, consentements ou IA.
---

# Revue de sécurité d'un changement

Référence complète : `docs/SECURITY_MODEL.md`. Règles applicables à toute tâche : `CLAUDE.md` §10.

## 1. Cadrer

- Ce que le changement expose ou protège : `SECURITY_MODEL.md` §1.
- Menaces concernées et parades attendues : §2.2.

## 2. Points de contrôle

**Autorisation et isolation** (§5, §6, §7)
- Lecture et écriture passent par un service qui appelle `AccessPolicy.require` ou `filter_query` ; aucun contrôle dans un endpoint ni à la main dans un dépôt.
- Ordre de vérification du §6.2 respecté.
- Filtrage dans la requête SQL, avant tri, comptage, pagination, agrégation.
- Rôles lus en base, jamais depuis le jeton ; `X-Organization-Id` vérifié contre les adhésions.
- Ressource inaccessible ou d'une autre organisation → 404 identique à une ressource inexistante.
- Aucun accès ajouté à `central_supervisor` ou `platform_operator` sur un contenu privé.
- Pas de fuite indirecte : compteurs, suggestions, liens, erreurs, notifications (§6.4, INV-9).

**Zone publique** (§8, §15)
- Seul `modules/publication/publisher/` écrit dans `kimoko_public` et le bucket `public`.
- `public-api` et le portail n'ont aucune variable de connexion privée.
- Copie publique générée et nettoyée, jamais copiée telle quelle (§12.6).

**Fichiers** (§12)
- Chaîne de vérification du téléversement (§12.1) : taille, empreinte, type par *magic bytes*, antivirus.
- Types autorisés (§12.2), archives ZIP (§12.3), isolement des traitements (§12.4).
- Fichiers privés servis seulement par URL présignée courte (§12.5).

**Chiffrement, clés, secrets** (§9, §13.9)
- Chiffrement d'enveloppe KEK/DEK respecté ; aucune clé ni secret dans le code, les tests, les journaux, les erreurs.
- Nouvelle variable : documentée avec une valeur factice dans `.env.example`.

**Journal et journaux techniques** (§11, `docs/ARCHITECTURE.md` §19.1)
- Toute opération métier journalisée dans la même transaction et ajoutée au catalogue.
- Aucun contenu documentaire ni donnée personnelle dans aucun journal (`test_log_redaction.py`).

**Sécurité applicative** (§13) : entrées, sorties, injection (SQL paramétré uniquement), CORS/CSRF, énumération d'identifiants, dépendances (licence, maintenance, audit).

**Données personnelles et savoirs communautaires** (§14) : déclaration de l'auteur, pièce justificative pour `community_knowledge`, `sacred` jamais publiable, colonnes sensibles chiffrées, données de test fictives.

**Hors connexion** (§16) : aucune action irréversible sans réseau.

**IA** (§17, phase 2) : rien n'est envoyé à un modèle sans `AiGateway` et `AuthorizedPassage` ; sortie `origin='ai'`, `validation_level='proposed'`.

## 3. Tests attendus

Selon `SECURITY_MODEL.md` §20 : canaris, isolation RLS, matrice de permissions, parité 404, isolation des conteneurs, fichiers piégés, rédaction des journaux. Aucun ne se modifie pour passer.

## 4. Restitution

Lister dans la PR : points vérifiés, risques résiduels, tests ajoutés. Un risque qui exige une décision : s'arrêter et demander (`CLAUDE.md` §12.6), ou ADR si c'est un choix technique (skill `rediger-adr`).
