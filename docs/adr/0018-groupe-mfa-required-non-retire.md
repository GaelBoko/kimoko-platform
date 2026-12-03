# 0018 — Le groupe `mfa-required` n'est pas retiré automatiquement

- Statut : accepté (par Gael le 03/12/2026)
- Date : 03/12/2026
- Tâche : E1.5d (E1.5d2)
- Règles concernées : SEC-01, DEP-14, INV-5, H-27 (ADR 0015), **H-30** (nouvelle hypothèse)

## Contexte

Keycloak demande le second facteur aux comptes du groupe `mfa-required` (H-27, ADR 0015). L'application place un compte dans ce groupe quand elle lui accorde un rôle sensible (`org_admin`, `archivist`, `central_supervisor`, `platform_operator`, SECURITY_MODEL §4.2). L'interface `IdentityProvider` (E1.5c) prévoit aussi de **retirer** un compte du groupe quand il ne détient plus aucun rôle sensible.

Pour savoir qu'un membre ne détient plus aucun rôle sensible, il faut lire ses rôles dans **toutes** ses organisations et ses rôles de plateforme. Or l'administrateur qui modifie les rôles agit dans le contexte de son organisation : la RLS lui cache, à juste titre, les adhésions du membre ailleurs (INV-5). Pour les lire, il faudrait une fonction `SECURITY DEFINER` ou un contexte système, ce qui élargirait la surface d'accès pour un gain faible.

## Décision

🟡 **HYPOTHÈSE H-30** : en phase 1, l'application **ajoute** un compte au groupe `mfa-required` quand elle lui accorde un rôle sensible, et **ne l'en retire jamais automatiquement**.

- L'ajout est fait **avant** la validation de la transaction : si Keycloak ne répond pas, rien n'est écrit (`503`), et une nouvelle tentative est sûre (l'opération est idempotente).
- Un compte qui a perdu tous ses rôles sensibles continue de présenter un second facteur à la connexion. C'est plus strict que nécessaire, jamais moins.
- Le retrait reste possible à la main dans la console d'administration de Keycloak, par l'exploitant.
- La règle est isolée dans `identity/services/members.py` (`MemberService.set_roles`) : c'est le seul endroit à modifier si la décision change.

## Options écartées

- **Retirer du groupe en lisant toutes les adhésions** par une fonction `SECURITY DEFINER` : affaiblit l'isolation entre organisations (INV-5) pour un confort d'utilisateur.
- **Retirer du groupe en ne regardant que l'organisation courante** : un archiviste d'une autre organisation perdrait l'exigence de second facteur côté Keycloak. L'application refuserait encore ses actions sensibles (SEC-01, contrôle applicatif), mais l'enrôlement et la défense en profondeur seraient perdus.
- **Recalcul périodique par une tâche système** : possible plus tard (E13, supervision), une fois le contexte système et le journal en place.

## Conséquences

- Code : aucun appel `require_second_factor(..., required=False)` en phase 1.
- Données : aucune migration.
- Réversibilité : une tâche ultérieure pourra recalculer le groupe pour tous les comptes, sans perte d'information (le groupe est dérivé des rôles en base).
