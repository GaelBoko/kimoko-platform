# RCT-E4-18 — Apparence « Le Registre » : couleurs, polices, lisibilité

| | |
|---|---|
| Tâche | F2 (socle visuel) |
| Version minimale | `epic/E4-front` après fusion de F2 ; `web` reconstruit (`make dev`) |
| Durée | ~10 min |
| Règles vérifiées | Accessibilité (contraste, focus, cibles), usage sur mobile et connexion faible, H-16 |

## Objectif

Vérifier que les écrans existants prennent les couleurs et les polices de la direction « Le Registre » sans changer de disposition, et que les textes en français et en lingala s'affichent correctement.

## Prérequis

Compte `author@dev.local`, au moins un document avec une page et un bloc de texte. Système réglé en mode clair.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Se connecter, ouvrir « Mes documents » | Fond papier clair, texte encre, titres en police à empattements, liens couleur latérite. La disposition est celle d'avant. | | |
| 2 | Ouvrir un document puis une page ; dans un bloc de texte, saisir `Mbɔ́tɛ, ɛ̂ ɔ̌ « mémoire » : œuvre` et enregistrer | Chaque accent reste posé sur sa lettre ; aucun carré vide ni changement de police au milieu d'un mot. | | |
| 3 | Parcourir l'écran avec Tab | Chaque élément actif a un contour latérite épais et visible. | | |
| 4 | Outils de développement, onglet réseau, filtre « Font », recharger sans cache | Les polices viennent de l'application elle-même (`/assets/*.woff2`), aucune d'un autre site. | | |
| 5 | En largeur 375 px, parcourir « Mes documents », un document, une page | Aucun défilement horizontal ; boutons et champs hauts de 44 px au moins. | | |
| 6 | Passer le système en mode sombre | L'écran passe en sombre et reste lisible (couleurs provisoires). | | |

## Limites connues

- La marge de registre, le bandeau et la mise en page des maquettes arrivent avec F3 à F5.
- Les couleurs du mode sombre sont provisoires, en attente de validation.

## Remise en état

Aucune.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | `task/front-F2-visual-base` | Claude | non jouée | Contrastes des couleurs couverts par `apps/web/tests/theme.test.tsx` ; étapes 1, 5 et 6 et l'affichage du lingala observés par un navigateur piloté sur une pile jetable (375, 768, 1440 px) |
