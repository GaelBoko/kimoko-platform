# RCT-E4-21 — « Éditeur de page » : ajouter un très gros fichier

| | |
|---|---|
| Tâche | E4.7e (complément) |
| Version minimale | `epic/E4-front` après fusion de `task/front-hash-incremental` ; `web` reconstruit (`make dev`) |
| Durée | ~15 min, plus selon le débit |
| Règles vérifiées | P2, SEC-07, H-24 |

## Objectif

Un fichier proche de la limite de son type est lu, envoyé et vérifié, sans que l'application se fige ni se ferme, y compris sur un téléphone.

## Prérequis

[RCT-E4-14](RCT-E4-14-ajouter-un-fichier.md) jouée. Stockage, antivirus et `worker` démarrés. Si possible, un téléphone Android d'entrée de gamme en plus de l'ordinateur.

## Données

Un PDF **fictif** d'environ 400 Mo (limite d'un PDF : 500 Mio).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Dans l'éditeur d'une page, « Ajouter un fichier », choisir le PDF, « Ajouter à la page » | « 1 sur 3 » : la barre avance régulièrement du début à la fin de la lecture. | | |
| 2 | Pendant la lecture, saisir une légende et faire défiler la page | La saisie et le défilement restent utilisables. | | |
| 3 | Laisser aller jusqu'au bout | « 2 sur 3 », « 3 sur 3 », puis « Bloc N · PDF » avec taille et empreinte. Aucun refus pour empreinte différente. | | |
| 4 | Recommencer, puis « Annuler » pendant la lecture | Le formulaire se vide ; aucun bloc n'est ajouté. | | |
| 5 | Rejouer les étapes 1 à 3 sur le téléphone | L'onglet ne se ferme pas et ne se recharge pas. Noter la durée de la lecture. | | |

## Limites connues

- La lecture n'est pas conservée : quitter la page l'abandonne.
- La lecture se fait dans l'écran lui-même (pas dans un processus séparé) : de brefs à-coups sont possibles sur un appareil lent.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | `task/front-hash-incremental` | Claude | non jouée | Empreinte couverte par `apps/web/tests/upload.test.ts` ; 500 Mio mesurés dans Chromium sur ordinateur (lecture seule, sans envoi). Jamais essayé sur un téléphone ni contre le vrai stockage |
