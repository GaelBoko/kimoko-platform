# 0027 — Un contributeur invité est un membre actif de l'organisation (H-36)

- Statut : proposé
- Date : 07/12/2026
- Tâche : E4.6
- Règles concernées : H-08, DOM-12, INV-5, **H-36** (nouvelle hypothèse)

## Contexte

`POST /documents/{id}/members` accepte `{ "user_id" }` ou `{ "email" }` sans dire ce que devient une adresse inconnue. Créer un compte et une adhésion relève de `org.members.manage`, que l'auteur n'a pas. Par ailleurs la matrice donne `document.invite` à l'administrateur d'organisation sur tout document qu'il lit : en s'invitant lui-même sur un document archivé, il verrait les brouillons, ce que DOM-12 exclut.

## Décision

🟡 **HYPOTHÈSE H-36** :

1. On n'invite qu'un **membre actif** de l'organisation, désigné par son identifiant ou son adresse. Aucun compte ni adhésion n'est créé ; l'administrateur invite d'abord la personne dans l'organisation.
2. **Personne ne s'invite soi-même**, et l'auteur n'est pas invité sur son document.
3. Un document scellé n'accepte plus d'invitation ; un retrait reste toujours possible.

## Options écartées

- **Inviter une adresse inconnue** (compte et adhésion créés au passage) : donnerait à tout auteur la gestion des membres.
- **Réserver l'invitation à l'auteur** : contredit la matrice des droits.

## Conséquences (code, données, migration, réversibilité)

- `documents.services.guests` ; aucune migration.
- Un auteur apprend si une adresse est celle d'un membre de son organisation (`UNKNOWN_MEMBER`) ; la limitation de débit (E15) borne le sondage.
- Un administrateur peut toujours inviter **une autre personne** sur un document archivé, qui verra alors ses brouillons : l'opération est journalisée et visible de l'auteur. À confirmer par Gael.
- Quitter l'organisation coupe l'accès, mais l'invitation reste enregistrée : une réadhésion la réactive. À traiter avec la gestion des membres (E13).
