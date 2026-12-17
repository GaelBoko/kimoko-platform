# RCT-E4-25 — « Qualifier un bloc » dans l'éditeur de page

| | |
|---|---|
| Tâche | F6 |
| Version minimale | `epic/E4-front` après fusion de F6 ; images `web` **et `api`** reconstruites (`make dev`) : le retrait de source (E4.5d) doit être dans l'API |
| Durée | ~20 min |
| Règles vérifiées | R19, H-01, H-35, INV-7 (affichage) |

## Objectif

Changer le statut d'un bloc avec une raison, demander un examen, lire l'historique, et voir l'écran suivre l'API quand un bloc en examen est verrouillé ou revient à « Proposé ».

## Prérequis

[RCT-E4-24](RCT-E4-24-editeur-en-registre.md) jouée : une page en construction de l'auteur avec deux blocs de texte, dont le bloc 1 avec une source ; [RCT-E4-05](RCT-E4-05-qualifier-et-valider-un-bloc.md) pour le comportement de l'API.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Sur chaque bloc, regarder la ligne de badges | Statut, origine, validation, puis le lien « Qualifier » à droite ; « Historique de la qualification » replié dessous. | | |
| 2 | Cliquer « Qualifier » sur le bloc 2 | Le panneau s'ouvre, le focus est sur le premier statut ; cinq statuts, **pas** « validé » ; « Enregistrer la qualification » est le seul bouton plein. | | |
| 3 | Choisir « Interprétation », ne rien écrire, « Enregistrer la qualification » | « Écrivez la raison du changement. » sous le champ, le focus y va, aucune requête. | | |
| 4 | Écrire une raison, enregistrer | Panneau fermé, focus sur « Qualifier », « Qualification enregistrée. », statut « Interprétation » (relu depuis l'API). | | |
| 5 | Rouvrir, laisser le statut actuel, écrire une raison, enregistrer | « Choisissez un autre statut que l'actuel, ou demandez un examen. » | | |
| 6 | Bloc 1 : raison, « Demander un examen » | Dialogue « Demander l'examen du bloc 1 ? » ; Échap le ferme sans rien envoyer. | | |
| 7 | Recommencer et confirmer | Validation « En examen ». Rouvrir « Qualifier » : une note « Ce bloc est « En examen » », ni choix de statut ni raison. | | |
| 8 | Retirer la source du bloc 1 | Le bloc revient à « Proposé » **sans recharger** (H-35). | | |
| 9 | Redemander l'examen du bloc 1, puis modifier son texte et l'enregistrer | Le bloc revient à « Proposé » (H-35). | | |
| 10 | Ouvrir « Historique de la qualification » du bloc 1 | Liste la plus récente d'abord : changement, date, auteur (identifiant abrégé), raison ; « Une source a été retirée après l'examen. » et « Le contenu a été modifié après l'examen. » traduites. | | |
| 11 | Sur un bloc en examen ouvert dans un autre onglet (état périmé), changer son statut | Alerte « Ce bloc est en examen ou déjà examiné… », le bloc affiche son état réel. | | |
| 12 | À 375 px, en mode sombre | Aucun défilement horizontal ; boutons du panneau empilés ; texte lisible. | | |
| 13 | Ouvrir la page avec un compte sans droit de modification | Pas de « Qualifier » ; l'historique reste lisible. | | |

## Limites connues

- L'API n'expose aucun droit « qualifier un bloc » : l'action est visible dès que la page est modifiable, et l'API répond 403 si besoin (décision du 09/12/2026).
- Les auteurs de changements sont des identifiants (`changed_by` sans nom) ; `validated_by` n'est pas affiché.
- « Validé », « contesté » et « rejeté » ne sont jamais proposés à l'auteur (archiviste, E5).
- Une écriture de qualification relit la page et prend son `ETag` : une saisie en cours dans la fiche part avec ce nouvel `ETag`.
- Divergence de libellés non tranchée : `glossary.md` (« en examen », « validé ») contre `DOMAIN_MODEL.md` §2 (« à examiner », « validée »). L'interface suit le glossaire.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 09/12/2026 | `task/front-F6-qualify-block` | Claude | non jouée | Étapes 2 à 10 faites par script sur une pile jetable (API réelle) ; couvert par `apps/web/tests/qualify.test.tsx` |
