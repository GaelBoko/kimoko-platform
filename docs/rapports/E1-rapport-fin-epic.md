# Rapport de fin d'epic E1 — Identité, organisations, rôles, isolation

- Date : 03/12/2026
- Branche : `epic/E1-identity` (b6748bb), poussée sur `origin`, pas encore fusionnée dans `main`
- Rédigé par : Claude Code, pour Gael

**État :** toutes les tâches d'E1 sont fusionnées dans `epic/E1-identity` et poussées. `make test` passe : 543 tests backend, 41 tests frontend (32 pour la PWA, 6 pour le portail, 3 pour i18n). `make lint` passe aussi.

## Ce qui est livré

| Tâche | Contenu |
|---|---|
| E1.1 | Tables d'identité (`organization`, `app_user`, `role`, `membership`, `membership_role`, `platform_role`, `processing_register`), droits et isolation par organisation (RLS) |
| E1.2a–d | Lecture de ses propres adhésions sans organisation active (H-25). Validation des jetons Keycloak et du second facteur (H-26). Création automatique du compte comme `visitor` de l'organisation principale. Flux Keycloak avec second facteur pour les rôles sensibles (groupe `mfa-required`, H-27) |
| E1.3a–b | `TenantContext`, `AccessPolicy` et matrice de 33 permissions, en-tête `X-Organization-Id` |
| E1.4 | RLS sur toutes les tables à `organization_id`, contexte de plateforme ; test général qui couvre automatiquement toute nouvelle table |
| E1.5a–f | Rôles réservés à leur portée (organisation ou plateforme), contrôle garanti par la base. `GET/PATCH /me`, `GET /organizations/{id}`. Passerelle d'administration Keycloak. Membres : liste, rôles, retrait, `LAST_ORG_ADMIN`. Invitations avec acceptation explicite (H-28). Commande `kimoko bootstrap`. Boîte de réception de dev Mailpit |
| E1.6a–b | PWA : connexion PKCE, choix de l'organisation active, bandeau `MFA_REQUIRED`, écran « Membres », invitations (envoyer, accepter) |

Fiches de recette : [RCT-E1-01](../recette/RCT-E1-01-connexion-et-second-facteur.md) à [RCT-E1-06](../recette/RCT-E1-06-inviter-un-membre.md). ADR [0013](../adr/0013-perimetre-personnel-adhesions.md) à [0019](../adr/0019-boite-de-reception-de-developpement.md), tous acceptés.

## Critères d'acceptation

| Critère | Vérifié par |
|---|---|
| ⛔ Un utilisateur de A ne voit aucune ligne de B, même en SQL direct avec `app_rw` | `tests/invariants/test_inv_05_tenant_isolation.py` et `tests/security/test_rls_tenant_tables.py`, sur toutes les tables à `organization_id` |
| ⛔ Une ressource de B demandée par A répond 404, jamais 403 | `test_inv_05_…` (via l'API), tests des membres et des invitations |
| Un nouveau compte libre est `visitor` de l'organisation principale | `test_authentication.py`, `test_me_api.py` |
| ⛔ `central_supervisor` ne lit aucune table de contenu | `test_sql_platform_context_reads_no_tenant_table` |
| Un rôle sensible sans second facteur reçoit `403 MFA_REQUIRED` | `test_members_api.py`, `test_organization_context.py`, tests unitaires d'`AccessPolicy` |
| Retirer le dernier administrateur donne `LAST_ORG_ADMIN` | `test_members_api.py`, y compris deux administrateurs qui se retirent en même temps |

Ces critères sont vérifiés par les tests automatiques seulement : la démonstration 🎬 (RCT-E1-07) n'est pas jouée, les démos étant en pause.

## Écarts et divergences à connaître

- **RLS dès E1.1 et non en E1.4** : `DATABASE_DESIGN` §20.2 l'impose ; l'option la plus restrictive a été retenue.
- **ROADMAP corrigée** : elle annonçait 34 permissions, `SECURITY_MODEL` §5.3 en compte 33.
- **`kimoko bootstrap`** : option `--hosting-country` ajoutée, non prévue dans la commande documentée ; la documentation est à jour.
- **Opération journalisée** : le code utilise `USER_INVITED`, nom déjà présent au catalogue, plutôt qu'un nouveau nom. `INVITATION_ACCEPTED` a été ajouté au catalogue.
- **Taille des PR au-dessus de la cible de 600 lignes** : E1.2b (602), E1.4 (605), E1.5c (708), E1.5b (≈1 120) et E1.5e1 (1 079). Les tests et la documentation en forment une bonne part.
- **Contrôle de portée des rôles** : prévu en code seulement, il est aussi garanti par la base depuis E1.5a.

## Reporté (avec sa tâche cible)

- **Journal d'audit (E2)** : aucune opération d'E1 n'est encore journalisée, faute de table `audit_log`. Les points d'appel sont marqués `TODO(E2)` dans le code.
- **Notifications et purge (E2)** : l'e-mail qui prévient un compte déjà actif d'une invitation arrive en E2.6 ; la purge des invitations expirées (`identity.cleanup_invitations`) attend Procrastinate.
- **Objet `can` sur les ressources (E4)** : seule `GET /organizations/{id}` le porte aujourd'hui.
- **Routes de plateforme** : la dépendance de contexte de plateforme (`/platform/*`) sera ajoutée avec le premier endpoint de plateforme.
- **`PATCH /organizations` (E13).**
- **`kimoko seed-dev`** doit être complété avec une deuxième organisation pour la démonstration RCT-E1-07.

## Risques et points ouverts

- **Partie MFA des fiches non jouée** : les étapes qui demandent le code à usage unique de `admin@dev.local` (RCT-E1-05 partie B, RCT-E1-06) sont à jouer par Gael.
- **Sécurité des dépendances** : i18next a une vulnérabilité modérée, présente avant E1. Le durcissement des images (rapport Trivy d'E0, ADR 0012) reste à planifier.
- **Tests sous Windows** : quand la stack et les conteneurs de test tournent en même temps, des erreurs de connexion apparaissent parfois au hasard ; il suffit de relancer. Ne pas reconstruire `api` pendant `pytest`.

## Pour clore l'epic

1. Jouer RCT-E1-07 quand les démos reprennent (compléter `seed-dev` à ce moment-là).
2. Fusionner `epic/E1-identity` dans `main`, sur décision de Gael.
3. Démarrer E2 (journal chaîné et outbox), sur instruction.
