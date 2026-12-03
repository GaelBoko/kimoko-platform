# 0015 — Flux de connexion Keycloak avec second facteur conditionnel

- Statut : accepté (par Gael le 03/12/2026)
- Date : 02/12/2026
- Tâche : E1.2d
- Règles concernées : DEP-14, SEC-01, **H-26** (ADR 0014), **H-27** (nouvelle hypothèse)

## Contexte

DEP-14 demande un second facteur (TOTP, WebAuthn) **requis par flux conditionnel pour les groupes correspondant aux rôles sensibles**. La vérification finale reste applicative (SEC-01, E1.2c) : l'API accepte un jeton dont `acr` vaut `mfa` ou dont `amr` contient `otp`, `hwk`… (H-26). Trois points ne sont pas fixés :

1. comment Keycloak sait qu'un compte est sensible, alors que les rôles Kimoko sont en base et jamais dans Keycloak (CLAUDE.md §10.1) ;
2. comment obtenir `acr = mfa` et un `amr` dans le jeton ;
3. comment un compte sensible sans second facteur l'enregistre. Keycloak 26.0 n'a ni « Condition - credential » ni « Condition - sub-flow executed ».

## Décision

🟡 **HYPOTHÈSE H-27** :

- **Marqueur** : groupe Keycloak `mfa-required`, qui porte le rôle de realm `mfa-required`. Ce rôle ne donne **aucune** permission : il sert uniquement de condition au flux. En développement, `create-dev-users.sh` y place les comptes visant `archivist`, `org_admin`, `central_supervisor` et `platform_operator`. En E1.5, l'application devra ajouter un membre au groupe quand elle lui attribue un rôle sensible (client `kimoko-admin`). Un oubli reste sans danger, puisque l'API exige le second facteur quoi qu'il arrive (SEC-01).
- **Flux** `kimoko browser` (déclaré dans `browserFlow`), niveaux `acr.loa.map = {"pwd": 1, "mfa": 2}` :
  - niveau 1 : mot de passe, puis, si le compte porte `mfa-required`, un second facteur ;
  - niveau 2 « mfa » : second facteur, exécuté quand le client demande `acr_values=mfa` (montée en niveau).
- **Second facteur** : WebAuthn en alternative s'il est enregistré, sinon OTP. L'OTP est seul et `REQUIRED` dans son sous-flux, ce qui permet à Keycloak de faire enrôler TOTP pendant la connexion.
- **`amr`** : chaque méthode porte sa référence (`pwd`, `otp`, `hwk`) ; le mappeur `oidc-amr-mapper` du client `kimoko-web` la place dans le jeton d'accès.

## Vérification (Keycloak 26.0.8 jetable, connexion navigateur scriptée avec PKCE)

| Cas | Jeton | Second facteur pour l'API |
|---|---|---|
| Auteur | `acr=pwd`, `amr=["pwd"]` | non |
| Auteur, `acr_values=mfa` | enrôlement TOTP, `acr=mfa` | oui |
| Compte sensible, 1re connexion | enrôlement TOTP, `acr=pwd`, `amr=["pwd"]` | **non** |
| Compte sensible, connexions suivantes | OTP demandé, `amr=["pwd","otp"]` | oui |
| Compte sensible, `acr_values=mfa` | OTP demandé deux fois, `acr=mfa` | oui |

## Conséquences et limites

- **Première connexion d'un compte sensible** : Keycloak ne compte pas l'enrôlement comme une authentification par OTP. Le premier jeton ne porte donc pas de second facteur, et l'API refuse les permissions sensibles (`403 MFA_REQUIRED`) jusqu'à la reconnexion suivante. Ce refus est sûr. La PWA (E1.6) devra proposer de se reconnecter quand elle reçoit `MFA_REQUIRED`.
- **Double demande d'OTP** pour un compte sensible qui demande explicitement `acr_values=mfa` sur une session neuve (niveaux 1 et 2). La PWA n'a pas à demander `mfa` à un compte sensible : son `amr` suffit.
- Un compte sans second facteur qui reçoit un rôle sensible devra enrôler TOTP à sa prochaine connexion. WebAuthn s'ajoute ensuite depuis la console de compte.
- Le realm de `make dev` déjà importé n'est **pas** mis à jour (`--import-realm` ignore un realm existant) : il faut le recréer (`make reset-dev`).
- Test statique : `backend/tests/security/test_keycloak_realm.py` (flux, cohérence avec `OIDC_MFA_ACR_VALUES`, `SECOND_FACTOR_AMR` et `SENSITIVE_ROLES`, aucun secret en clair).

## Options écartées

- **Rôles Kimoko copiés dans Keycloak** : contraire à CLAUDE.md §10.1 (rôles en base, par organisation).
- **OTP et WebAuthn tous deux en alternative** : un compte qui n'a aucun des deux ne peut pas se connecter (l'enrôlement n'est pas proposé, vérifié).
- **MFA pour tous les comptes** : SECURITY_MODEL §4.2 la rend seulement recommandée pour les rôles non sensibles.
- **`acr` seul (pas de `amr`)** : il faudrait que la PWA connaisse les rôles avant la connexion pour demander `mfa`.
