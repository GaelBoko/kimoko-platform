# 0099 — Lecture du journal de l'organisation réservée à l'administrateur

- Statut : proposé
- Date : 31/12/2026
- Tâche : E13.1a
- Règles concernées : INV-4, INV-5, INV-6, SEC-01

## Contexte

`GET /audit` donne le journal complet de l'organisation active : qui a fait quoi, sur quel objet et quand. La matrice de `SECURITY_MODEL.md` §5.3 accorde `audit.read` sans restriction à l'`org_admin` **et** à l'`archivist`. La décision de réalisation d'E13.1a ouvre la route à l'`org_admin` seul. Les deux ne concordent pas : la question revient à Gael.

## Décision (hypothèse, option la plus restrictive)

1. `GET /audit` est réservé à l'`org_admin`, avec second facteur. L'`archivist` reçoit `403 FORBIDDEN_ACTION`.
2. La matrice et le code des permissions ne changent pas. La restriction tient dans une constante, `JOURNAL_READER_ROLES` (`admin/policies.py`), lue par la règle `AuditReadRule` pour la décision comme pour la condition SQL.
3. `GET /documents/{id}/audit` (journal d'un document, cellule `own` de l'auteur) est reporté.

## Options écartées

- Suivre la cellule ✔ de l'archiviste : plus large, et une ouverture se retire moins bien qu'elle ne s'accorde.
- Retirer la cellule de la matrice : elle servira aussi au journal d'un document ; la changer préjugerait de cette décision.

## Conséquences

- Aucune donnée ni migration. Ouvrir la route à l'archiviste : ajouter `archivist` à la constante, adapter les tests, la spécification et la fiche RCT-E13-08.
- Tant que l'ADR n'est pas tranché, la matrice accorde plus que la route ; la note de `SECURITY_MODEL.md` §5.3 le dit.
