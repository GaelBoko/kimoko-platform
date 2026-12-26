# RCT-E4-19 — « Éditeur de page » : statut d'un bloc, citer et retirer une source

| | |
|---|---|
| Tâche | E4.7f |
| Version minimale | `epic/E4-front` après fusion d'E4.7f ; `api` et `web` reconstruits (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | R18, INV-8 (« Non sourcé »), H-34 (sources visibles), API-03 (conflit de version) |

## Objectif

Vérifier que chaque bloc dit son statut, son origine et sa validation, qu'on peut lui citer une source et la retirer, et qu'un bloc sans source l'annonce.

## Prérequis

Compte `author@dev.local`, un document à soi avec une page en construction contenant deux blocs de texte.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir la page | Sous chaque bloc : « Statut Fait documenté », « Origine Humaine », « Validation Proposé », puis « Non sourcé » et « Ajouter une source ». | | |
| 2 | Bloc 1, « Ajouter une source », puis aussitôt « Citer cette source » | « Choisissez un type. » et « Écrivez la référence. » ; rien n'est envoyé. | | |
| 3 | Choisir « Source orale », écrire une référence fictive et un emplacement, « Citer cette source » | Le formulaire se ferme ; la source s'affiche avec « type à confirmer par un archiviste » et l'emplacement ; « Non sourcé » disparaît du bloc 1. | | |
| 4 | Bloc 2, « Ajouter une source », « Reprendre une source », taper un mot de la référence | La source apparaît ; la choisir puis la citer l'ajoute au bloc 2. | | |
| 5 | Refaire l'étape 4 sur le bloc 2 | « Cette source est déjà citée dans ce bloc. » | | |
| 6 | Saisir comme adresse web `exemple` sur une nouvelle source | « L'adresse doit commencer par http:// ou https://. » | | |
| 7 | Bloc 1, « Retirer » | La source quitte le bloc ; « Non sourcé » revient. Elle reste proposée dans « Reprendre une source ». | | |
| 8 | Ouvrir la même page dans deux onglets ; modifier le titre dans le premier ; retirer une source dans le second | Message de conflit de version et « Recharger la version actuelle » ; rien n'est retiré. | | |

## Limites connues

- Le statut et la validation ne se changent pas encore à l'écran ([RCT-E4-05](RCT-E4-05-qualifier-et-valider-un-bloc.md) par l'API).
- La confirmation du type par un archiviste n'a pas d'écran.
- La référence stable d'une page (« Citer ») n'est pas jouée ici : voir [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) et, sur le portail, [RCT-E11-13](RCT-E11-13-lire-et-citer-une-page-publiee.md).

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | `task/E4.7f-trust-sources` | Claude | non jouée | Couvert par `apps/web/tests/sources.test.tsx` (API simulée) ; étapes 1, 3 et 4 (liste) essayées par un navigateur piloté contre l'API réelle sur une pile jetable (`frontend/e2e`, 375 px et bureau) |
| 26/12/2026 | task/E11.6b-publication-page | | non jouée | Limite « Citer » mise à jour. |
