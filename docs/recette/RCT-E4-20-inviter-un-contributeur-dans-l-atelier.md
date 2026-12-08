# RCT-E4-20 — « Atelier » : inviter un contributeur puis le retirer

| | |
|---|---|
| Tâche | E4.7g |
| Version minimale | `epic/E4-front` après fusion d'E4.7g ; `api` et `web` reconstruits (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | H-08, H-36 (membre actif seulement), R1 (brouillons), INV-5 |

## Objectif

Vérifier que l'auteur invite un membre de son organisation par son adresse, comprend les refus, et retire l'accès.

## Prérequis

Compte `author@dev.local` avec un document à soi contenant une page en construction ; un second membre actif de la même organisation, avec son propre compte.

## Étapes

Avant l'étape 5, le second membre ne trouve pas le document (aucune page archivée).

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Auteur : ouvrir le document | Section « Contributeurs invités », « Personne n'est invité sur ce document. » | | |
| 2 | « Inviter » sans rien saisir | « Écrivez une adresse électronique. » | | |
| 3 | Inviter `inconnu@exemple.org` | « Aucun membre de l'organisation n'a cette adresse… » | | |
| 4 | Inviter sa propre adresse | « Vous ne pouvez pas vous inviter, ni inviter l'auteur du document. » | | |
| 5 | Inviter le second membre | Il apparaît avec la date ; « Invitation enregistrée. » | | |
| 6 | L'inviter de nouveau | « Cette personne est déjà invitée. » | | |
| 7 | Second membre : « Mes documents », « Tous ceux que je peux lire », ouvrir le document | La page en construction est visible ; aucune section « Contributeurs invités ». | | |
| 8 | Auteur : « Retirer », puis annuler la confirmation | Rien ne change. | | |
| 9 | Auteur : « Retirer », puis confirmer | La personne disparaît de la liste. | | |
| 10 | Second membre : recharger et chercher le document | Il n'apparaît plus : un document sans page archivée n'existe pas pour les autres. | | |

## Limites connues

- La liste ne montre pas l'adresse des invités : l'API ne la donne pas.
- La confirmation est celle du navigateur ; le dialogue de la maquette viendra avec l'Atelier (F4).

## Remise en état

Retirer l'invitation si elle subsiste.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | `task/E4.7g-guests` | Claude | non jouée | Couvert par `apps/web/tests/guests.test.tsx` (API simulée) ; étapes 1, 5, 7, 9 et 10 essayées par un navigateur piloté contre l'API réelle sur une pile jetable (`frontend/e2e`) |
