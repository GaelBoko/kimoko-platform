# RCT-E4-29 — Boutons occupés ou inactifs : le focus reste au clavier

| | |
|---|---|
| Tâche | F13 |
| Version minimale | `epic/E4-front` après fusion de F13 ; image `web` reconstruite (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | accessibilité (focus, annonces), R1 (rien n'est envoyé deux fois) |

## Objectif

Vérifier que les boutons d'envoi ne deviennent plus `disabled` (le focus clavier ne tombe plus sur la page) : ils restent focalisables, marqués `aria-disabled`, ignorent l'action quand ils ne sont pas prêts, et l'écran annonce « Envoi en cours… ».

## Prérequis

Compte auteur avec un document en construction ; pour les étapes 7 et 8, compte administrateur (authentification renforcée).

## Étapes

Pour chaque étape : placer le focus au clavier (Tab) sur le bouton, appuyer sur Entrée, noter ce qui se passe, puis rappuyer sur Entrée pendant l'envoi.

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | « Nouveau document », titre vide, Entrée sur « Créer le document » | Rien n'est envoyé ; l'aide « Saisissez un titre… » reste visible ; focus conservé. | | |
| 2 | Saisir un titre, Entrée sur « Créer le document », Entrée encore | Une seule création ; « Envoi en cours… » annoncé ; focus sur le bouton pendant l'envoi. | | |
| 3 | « Modifier le document », changer la description, Entrée sur « Enregistrer » (deux fois) | Un seul envoi ; focus conservé ; puis « Modifications enregistrées. ». Sans changement : Entrée ne fait rien. | | |
| 4 | Atelier : titre de page, Entrée sur « Ajouter la page » (deux fois) | Une seule page ajoutée ; focus conservé. | | |
| 5 | Fiche de la page : changer « Section », Entrée sur « Enregistrer » (deux fois) | Un seul envoi ; focus conservé ; « Modifications enregistrées. ». | | |
| 6 | Bloc fichier : sans fichier, Entrée sur « Ajouter à la page » ; légende inchangée, Entrée sur « Enregistrer la légende » | Rien n'est envoyé ; focus conservé. | | |
| 7 | Membres : adresse vide, Entrée sur « Envoyer l'invitation » ; puis adresse, Entrée (deux fois) | Vide : rien. Rempli : une invitation, « Envoi en cours… ». | | |
| 8 | Membres : « Enregistrer les rôles » sans changement, puis avec changement ; « Retirer » ; « Afficher plus de membres » | Sans changement : rien. Avec : un seul envoi. Focus conservé. | | |
| 9 | « Accepter l'invitation de … » (compte invité), Entrée deux fois | Une seule acceptation ; « Envoi en cours… ». | | |
| 10 | Champs d'un document scellé ; page non modifiable | Restent réellement désactivés (`disabled`), hors parcours clavier. | | |
| 11 | 375, 768, 1440 px | Pas de défilement horizontal ; cibles ≥ 44 px ; boutons inactifs à 50 % d'opacité. | | |

## Limites connues

- Contrôle navigateur du 09/12 : étapes 1 à 6 et 11 jouées par script (axe 0 violation, aucune erreur console) ; les écrans Membres et invitations (7 à 9) n'ont été vérifiés que par tests unitaires, la pile d'audit ne fournissant pas d'administrateur avec authentification renforcée.
- Un lecteur d'écran n'a pas été essayé : l'annonce est vérifiée par la présence d'une zone `role="status"`.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
