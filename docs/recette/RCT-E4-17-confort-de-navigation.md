# RCT-E4-17 — Naviguer dans l'application : titres, mobile, erreurs, retour après reconnexion

| | |
|---|---|
| Tâche | F1 (corrections de l'audit du front) |
| Version minimale | `epic/E4-front` après fusion de F1 ; `web` reconstruit (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | INV-5 (introuvable), accessibilité, usage sur mobile et connexion faible |

## Objectif

Vérifier que l'application reste lisible et utilisable sur téléphone, dit où l'on est, explique ses erreurs en français et ramène à l'écran quitté.

## Prérequis

[RCT-E4-11](RCT-E4-11-atelier.md) jouée : compte `author@dev.local`, au moins un document avec une page. Outils de développement du navigateur disponibles.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Se connecter, ouvrir « Mes documents », puis un document | Chaque écran a un grand titre ; l'onglet du navigateur le reprend, suivi de « · Kimoko ». | | |
| 2 | Au clavier seul : atteindre « Mes documents », Entrée, puis Tab | Le focus part du contenu du nouvel écran, pas du début du bandeau. | | |
| 3 | Créer un document intitulé de 120 lettres sans espace ; l'ouvrir en largeur 375 px | Le titre passe à la ligne ; aucun défilement horizontal, ni dans la liste ni dans l'atelier. | | |
| 4 | En largeur 375 px, toucher les liens, boutons, listes et cases | Chaque cible fait au moins 44 px de haut. | | |
| 5 | Saisir à la fin de l'adresse `/nulle-part` (voir la note) | « Adresse introuvable » et « Retour à l'accueil », rien en anglais. | | |
| 6 | Même chose avec `/pages/pas-un-identifiant` | « Introuvable, ou vous n'y avez pas accès. », sans bouton « Réessayer ». | | |
| 7 | Sur « Mes documents », recharger la page, puis « Se connecter » | Retour sur « Mes documents », pas sur l'accueil. | | |
| 8 | Outils de développement, réseau « hors ligne », puis ouvrir un document non encore consulté | Message d'échec avec « Réessayer ». Réseau rétabli, le bouton affiche le document. | | |
| 9 | Rechercher un mot absent de tous les titres | « Aucun document ne correspond à ces filtres. Modifiez la recherche ou l'état. » | | |
| 10 | Outils de développement, onglet réseau, recharger sans cache | Le fichier JavaScript porte `content-encoding: gzip` (ou la compression du proxy). | | |

Note (étapes 5 et 6) : charger l'adresse puis « Se connecter » ; la connexion ramène à l'adresse demandée.

## Limites connues

- Le formulaire de création repousse toujours la liste : il sera revu avec l'écran « Mes documents » (F3).
- L'apparence « Le Registre » n'est pas encore appliquée (F2 et suivantes).

## Remise en état

Supprimer le document au titre long n'est pas nécessaire ; `make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | `task/front-F1-corrections` | Claude | non jouée | Démonstrations en pause. Couvert par `apps/web/tests/frontCorrections.test.tsx` (API simulée) ; étapes 1 à 7 et 10 essayées en tout ou partie par un navigateur piloté contre l'API réelle sur une pile jetable ; étapes 8 et 9 non essayées en navigateur |
