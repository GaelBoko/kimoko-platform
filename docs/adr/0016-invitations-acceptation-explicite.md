# 0016 — Invitations : table `invitation` et acceptation explicite

- Statut : accepté (par Gael le 03/12/2026)
- Date : 03/12/2026
- Tâche : E1.5e (E1.5e1)
- Règles concernées : INV-4, INV-5, SEC-01, DEP-14, H-25 (ADR 0013), H-30 (ADR 0018), **H-28** (nouvelle hypothèse)

## Contexte

`POST /organizations/{org_id}/invitations` doit créer le compte d'identité, envoyer l'e-mail d'invitation, et les rôles sont « attribués dans l'application, à l'acceptation » (SECURITY_MODEL §4.4). Le pack ne dit pas où l'invitation vit entre l'envoi et l'acceptation, ni comment la personne accepte. Le DDL de référence ne contient aucune table d'invitation, alors que DEPLOYMENT §19 prévoit une tâche `identity.cleanup_invitations`.

Gael a tranché le 02/12/2026 : une table `invitation` et une acceptation explicite par `POST /me/invitations/{id}:accept`. Restent à fixer la durée de validité, le comportement d'une nouvelle invitation et le moment où le second facteur devient exigé.

## Décision (🟡 H-28)

- **Table `app.invitation`** (base privée, RLS d'organisation `tenant_isolation`) : `email` en minuscules, `subject` (identifiant Keycloak du compte invité), `roles text[]` (au plus 16), `status` ∈ {`pending`, `accepted`}, `invited_by`, `expires_at`, `accepted_at`, `accepted_by`. Une seule invitation `pending` par adresse et par organisation (index unique partiel).
- **Lecture par la personne invitée** : elle n'est pas encore membre. Une politique RLS en lecture seule, `own_invitation`, lui ouvre ses invitations dans le périmètre personnel (H-25), par correspondance entre `subject` et son `app_user.keycloak_sub`. `GET /me` les renvoie dans `pending_invitations` (sans les expirées).
- **Acceptation** : l'invitation est relue dans le périmètre personnel, puis verrouillée (`FOR UPDATE`) dans une transaction de l'organisation invitante. Cette transaction crée ou réactive l'adhésion, accorde les rôles (`granted_by` = la personne qui a invité) et passe l'invitation à `accepted`. Une invitation inconnue, expirée, déjà acceptée ou destinée à un autre compte donne `404`. Deux acceptations simultanées produisent un `200` et un `404`.
- **Invitation** : mêmes contrôles et mêmes règles de rôles que `PUT …/members/{user_id}/roles`. Un membre actif, reconnu par son compte ou son adresse, donne `409 MEMBER_ALREADY_EXISTS`. Réinviter la même adresse met à jour l'invitation en attente, même expirée (rôles, nouvelle échéance, même identifiant).
- **E-mail** : Keycloak n'envoie le lien de première connexion qu'à un compte qui n'a pas terminé sa configuration (adresse non vérifiée). Un compte actif n'est jamais invité à changer son mot de passe ; il voit l'invitation dans l'application (notification par e-mail en E2.6, DB-20). L'e-mail part après la validation : s'il échoue (`503`), l'invitation existe et une nouvelle invitation le renvoie.
- **Second facteur** : un rôle sensible place le compte dans le groupe `mfa-required` dès l'invitation, pour que la première connexion enrôle le second facteur, puis de nouveau à l'acceptation, ce qui est idempotent. Le groupe n'est jamais retiré automatiquement (H-30).
- **Validité** : 14 jours, réglable par organisation dans `organization.settings["invitation.ttl_days"]` (entier de 1 à 90 ; toute autre valeur donne la valeur par défaut). Le lien Keycloak reste valable 3 jours (E1.5c) ; une nouvelle invitation le renvoie. La purge des invitations expirées (`identity.cleanup_invitations`) arrive en E2 avec Procrastinate ; d'ici là, elles sont seulement ignorées.

## Options écartées

- **Adhésion créée dès l'invitation, avec les rôles** : contredit SECURITY_MODEL §4.4 (rôles à l'acceptation) et donne des droits à quelqu'un qui n'a rien accepté.
- **Acceptation implicite à la première connexion** : la personne ne choisit pas de rejoindre l'organisation. Une même adresse invitée par deux organisations les rejoindrait toutes les deux sans le savoir.
- **Invitations stockées dans Keycloak (attributs du compte)** : les rôles et les organisations vivent dans l'application (CLAUDE.md §10.1), et la RLS ne s'appliquerait pas.
- **Correspondance par adresse e-mail à l'acceptation** : l'adresse d'un compte peut changer ; l'identifiant Keycloak (`subject`) ne change pas.
- **`409` sur une nouvelle invitation de la même adresse** : n'offre aucun moyen de renvoyer un lien expiré.

## Conséquences

- Migration `20261203_E1_5_invitation` (révision `e1_5_private_invitation`), réversible ; `app_rw` a `SELECT`, `INSERT`, `UPDATE`, pas `DELETE` (la purge arrivera avec son propre droit en E2).
- Nouveau paramètre d'organisation `invitation.ttl_days` (DOMAIN_MODEL §14).
- Opérations `USER_INVITED` et `INVITATION_ACCEPTED` au catalogue, journalisées dès E2.
- Pas de retrait d'invitation en phase 1 (aucun endpoint au catalogue) ; une valeur `revoked` pourra s'ajouter au `CHECK` par migration.
- Si Gael choisit un autre comportement (par exemple une durée fixe, ou un refus de réinviter), seul ce service change : la table et la politique restent.
