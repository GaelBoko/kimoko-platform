# 0014 — Validation des jetons d'accès et attestation du second facteur

- Statut : accepté (par Gael le 03/12/2026)
- Date : 01/12/2026
- Tâche : E1.2b
- Règles concernées : SEC-01, DEP-14, INV-5, **H-26** (nouvelle hypothèse)

## Contexte

E1.2 valide les jetons Keycloak dans l'API privée (`SECURITY_MODEL.md` §4.3) et exige un second facteur pour les rôles sensibles (SEC-01) « d'après `acr`/`amr` ». Trois points ne sont pas fixés par le pack :

1. quelles valeurs de `acr` ou de `amr` attestent un second facteur ;
2. par quelle adresse l'API lit le jeu de clés : l'émetteur `OIDC_ISSUER` est l'adresse **publique** de Keycloak, derrière le proxy, que les conteneurs ne résolvent pas ;
3. quelle bibliothèque vérifie les signatures (aucune n'est citée au §5 de `CLAUDE.md`).

## Décision

🟡 **HYPOTHÈSE H-26** — Un jeton atteste un second facteur si :

- son `acr` appartient à `OIDC_MFA_ACR_VALUES` (JSON, défaut `["mfa"]`, le nom du niveau d'authentification forte configuré dans Keycloak, DEP-14) ;
- **ou** son `amr` (liste, RFC 8176) contient une méthode autre que le mot de passe : `mfa`, `otp`, `hwk`, `swk`, `sms`.

Tout autre jeton (pas de `acr`/`amr`, `acr` = `0` ou `1`, `amr` = `["pwd"]`, `amr` qui n'est pas une liste) est **sans** second facteur. Isolée dans `OIDC_MFA_ACR_VALUES` (configuration) et `kimoko.core.security.tokens.SECOND_FACTOR_AMR`.

Validation (`kimoko.core.security.tokens.TokenVerifier`) :

- clés lues à `OIDC_JWKS_URL`, **adresse interne** du realm (`http://keycloak:8080/realms/kimoko/protocol/openid-connect/certs` en développement) ; `iss` reste comparé à `OIDC_ISSUER` ;
- seules les clés de signature (`use = sig`) en `RS256` ou `ES256` sont retenues ; l'algorithme est lié à la clé (pas de `none`, pas de HMAC, pas de confusion d'algorithme) ;
- cache `OIDC_JWKS_CACHE_SECONDS` ; un `kid` inconnu déclenche un rechargement (rotation) ; deux tentatives sont espacées d'au moins 30 s ; pendant une panne de Keycloak, les clés déjà chargées continuent de servir ; sans aucune clé, `503 SERVICE_UNAVAILABLE` ;
- `exp` et `nbf` contrôlés contre `core.clock`, à ± 30 s ; `sub`, `iss`, `aud`, `exp` obligatoires ;
- tout échec donne la même réponse `401 UNAUTHENTICATED` ; la cause est journalisée sans le jeton ;
- la sonde `ready` de l'API privée ajoute `jwks`.

Bibliothèque : **PyJWT** (`pyjwt[crypto]`, licence MIT, maintenue, s'appuie sur `cryptography`), et **httpx** (BSD) passe des dépendances de développement aux dépendances d'exécution pour lire le jeu de clés en asynchrone.

## Options écartées

- **`acr` seul** : Keycloak ne renvoie un `acr` fort que si le flux par niveaux est configuré ; `amr` couvre les flux conditionnels. Accepter l'un ou l'autre suit le texte de SEC-01.
- **Toute valeur `amr` autre que `pwd`** : une méthode inconnue n'est pas une preuve ; liste fermée RFC 8176.
- **Découverte OpenID (`.well-known`)** : une requête de plus et l'adresse `jwks_uri` renvoyée serait publique ; une variable explicite est plus simple et plus sûre.
- **`PyJWKClient` de PyJWT** : synchrone (urllib), sans contrôle de la fréquence des rechargements.
- **authlib / joserfc / python-jose** : plus larges que le besoin ; python-jose n'est plus maintenue.

## Conséquences

- Configuration : `OIDC_JWKS_URL` (obligatoire) et `OIDC_MFA_ACR_VALUES` ajoutées à `ApiSettings`, `.env.example`, `docker-compose.yml` et `DEPLOYMENT.md` §8.
- E1.2c s'appuie sur `VerifiedToken.mfa` pour la règle SEC-01 ; E1.2d configure Keycloak pour émettre `acr = mfa` et un `amr` (DEP-14). Les deux réglages doivent rester cohérents : un changement de nom de niveau dans Keycloak impose de mettre à jour `OIDC_MFA_ACR_VALUES`.
- Tests : `tests/unit/core/test_tokens.py` (signature, émetteur, audience, temps, algorithmes, rotation, panne, second facteur), `tests/unit/test_entrypoints.py` (sonde `jwks`).
- Réversibilité : remplacer la bibliothèque ne touche que `core/security/tokens.py`.
