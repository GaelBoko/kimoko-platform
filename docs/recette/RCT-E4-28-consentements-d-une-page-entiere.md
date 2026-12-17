# RCT-E4-28 — Consentements d'une page entière

| | |
|---|---|
| Tâche | F11 |
| Version minimale | `epic/E4-front` après fusion de F11 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | H-11, INV-12 (affichage), R1 |

## Objectif

Enregistrer, lire et révoquer un consentement qui vaut pour la page entière (et non pour un seul bloc), sans casser l'écriture suivante d'un bloc.

## Prérequis

[RCT-E4-26](RCT-E4-26-sensibilite-et-consentements-dans-l-editeur.md) jouée : une page en construction de l'auteur avec un bloc de texte.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Sous « Blocs de la page », repérer « Consentements de la page » | Ligne repliée, avant le premier bloc. | | |
| 2 | L'ouvrir (clavier : Entrée) | `aria-expanded`, explication, « Aucun consentement enregistré pour la page entière. », « Enregistrer un consentement ». | | |
| 3 | « Enregistrer un consentement », nom fictif, valider | Formulaire « …sur la page » fermé, consentement listé **avec le nom** ; « Consentement enregistré. » ; focus sur « Enregistrer un consentement ». | | |
| 4 | Modifier le texte d'un bloc, « Enregistrer le bloc » | « Bloc 1 enregistré. », **aucune** alerte « Une autre modification… » (le consentement a changé la version de la page : elle est relue). | | |
| 5 | « Révoquer le consentement de … », Échap, puis confirmer | Échap rend le focus à « Révoquer » ; confirmer : « Non valide », « Consentement révoqué. », focus sur « Enregistrer un consentement ». | | |
| 6 | Ouvrir « Sensibilité et consentements » d'un bloc | Le consentement de la page n'y figure pas (seuls ceux du bloc). | | |
| 7 | Compte sans droit de lire les noms | « Vous ne pouvez pas lire les noms… », rien d'autre. | | |
| 8 | Page sans droit de modification | Liste seule, ni « Enregistrer » ni « Révoquer ». | | |
| 9 | 375, 768, 1440 px | Pas de défilement horizontal ; cibles ≥ 44 px. | | |

## Limites connues

- Pas de résumé de consentements de page dans l'en-tête : le nombre n'apparaît qu'une fois le panneau ouvert (l'API ne le fournit pas sur la page).
- Les consentements de blocs ne sont pas listés ici.
- L'API n'expose aucun droit « gérer les consentements » à l'écran : l'action est visible dès que la page est modifiable, l'API répond 403 si besoin.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
