# 0099 — Lecture du journal de l'organisation par l'administrateur et l'archiviste

- Statut : proposé
- Date : 31/12/2026
- Tâche : E13.1a
- Règles concernées : INV-4, INV-5, INV-6, SEC-01

## Contexte

`GET /audit` donne le journal complet de l'organisation active : qui a fait quoi, sur quel objet et quand. La matrice de `SECURITY_MODEL.md` §5.3 accorde `audit.read` sans restriction à l'`org_admin` **et** à l'`archivist`. La réalisation avait d'abord ouvert la route à l'`org_admin` seul, par prudence, en attendant l'avis de Gael.

## Décision (Gael : l'archiviste suit la matrice)

1. `GET /audit` est ouvert à l'`org_admin` et à l'`archivist`, avec second facteur (`MFA_REQUIRED` sinon). Tout autre rôle reçoit `403 FORBIDDEN_ACTION`. Aucun écart avec la matrice.
2. La matrice et le code des permissions ne changent pas. Les rôles lecteurs tiennent dans une constante, `JOURNAL_READER_ROLES` (`admin/policies.py`), lue par la règle `AuditReadRule` pour la décision comme pour la condition SQL (filtre sur l'organisation active, INV-4).
3. `GET /documents/{id}/audit` (journal d'un document, cellule `own` de l'auteur) est reporté.

## Options écartées

- Réserver la route à l'`org_admin` : plus restrictif, mais en désaccord avec la matrice.
- Retirer la cellule de la matrice : elle servira aussi au journal d'un document.

## Conséquences

- Aucune donnée ni migration. Le `404` pour une autre organisation et le filtre SQL restent inchangés.
- L'archiviste lit tout le journal de son organisation : identifiants, codes et états seulement, jamais de contenu ni de donnée personnelle.
