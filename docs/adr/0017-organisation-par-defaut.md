# 0017 — Organisation par défaut d'un membre

- Statut : accepté (par Gael le 03/12/2026)
- Date : 02/12/2026
- Tâche : E1.5b
- Règles concernées : INV-5, H-25 (ADR 0013), **H-29** (nouvelle hypothèse)

## Contexte

`GET /me` doit renvoyer l'**organisation par défaut** du membre (API_SPECIFICATION §8.1, dossier technique §7). La PWA la propose comme organisation active à la connexion (E1.6). Aucun document ne dit comment la déterminer, et le schéma n'a pas de colonne pour la stocker (`app_user` n'a ni `default_organization_id` ni préférence).

Tout membre est `visitor` de l'organisation principale (provisionnement juste à temps ✅). Si l'on proposait toujours cette organisation, un auteur ou un archiviste d'une autre organisation tomberait d'abord sur le portail des visiteurs.

## Décision

🟡 **HYPOTHÈSE H-29** : l'organisation par défaut est **calculée**, jamais stockée en phase 1 :

1. la plus ancienne adhésion **active** hors organisation principale dans laquelle le membre a **au moins un rôle** (à date égale : la plus petite valeur d'identifiant) ;
2. sinon l'organisation principale, si l'adhésion y est active ;
3. sinon `null`.

La règle est isolée dans `identity/domain/default_organization.py` (`default_organization`) : elle est pure, testée unitairement, et c'est le seul endroit à modifier si la décision change. Le membre choisit librement une autre organisation dans l'interface ; ce choix reste local au client (E1.6).

## Options écartées

- **Toujours l'organisation principale** : simple, mais renvoie les membres d'une organisation vers leur rôle de visiteur.
- **Colonne `app_user.default_organization_id` modifiable par `PATCH /me`** : demande une migration et un nouveau champ d'API, sans besoin exprimé. On l'ajoutera, avec un ADR, si Gael veut une préférence persistante (l'ajout ne casse rien : la règle calculée deviendrait la valeur de repli).
- **Dernière organisation utilisée** : demande d'enregistrer l'activité du membre (minimisation, SECURITY_MODEL §13).

## Conséquences

- Code : `identity/domain/default_organization.py`, `ProfileService` ; aucune migration.
- Données : rien n'est stocké ; aucune donnée personnelle supplémentaire.
- Sécurité : le calcul ne lit que les adhésions du membre, dans son périmètre personnel (H-25, RLS `own_membership`) ; il ne peut pas révéler une autre organisation (INV-5).
- Réversibilité : totale.
