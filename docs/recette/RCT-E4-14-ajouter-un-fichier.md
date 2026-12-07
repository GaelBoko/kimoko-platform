# RCT-E4-14 — « Éditeur de page » : ajouter une image, un PDF et un son (P2)

| | |
|---|---|
| Tâche | E4.7e |
| Version minimale | `epic/E4-front` après fusion d'E4.7e ; `api`, `worker` et `web` reconstruits (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P2, SEC-07, H-24 |

## Objectif

Envoyer un fichier depuis l'application, suivre sa vérification et le voir devenir un bloc de la page.

## Prérequis

[RCT-E4-11](RCT-E4-11-atelier.md) jouée : une page en construction de `author@dev.local`. Stockage, antivirus et `worker` démarrés. Fichiers **fictifs** seulement.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Dans l'éditeur d'une page, descendre à « Ajouter un fichier » | Champ « Fichier », types acceptés, « Légende (facultative) » ; « Ajouter à la page » est inactif. | | |
| 2 | Choisir une image JPEG de quelques Mo, écrire une légende, « Ajouter à la page » | Étapes « 1 sur 3 », « 2 sur 3 » avec la taille envoyée, « 3 sur 3 » ; puis « Bloc N · Image » avec type, taille, empreinte et légende. Le formulaire se vide. | | |
| 3 | Ajouter un PDF de plus de 5 Mo (plusieurs morceaux) | La taille envoyée progresse en plusieurs fois ; « Bloc N · PDF ». | | |
| 4 | Ajouter un enregistrement WAV ou M4A | « Bloc N · Audio ». | | |
| 5 | Pendant un envoi, modifier la légende | La légende enregistrée est celle saisie au moment de l'ajout. | | |
| 6 | Revenir à l'atelier puis rouvrir la page | Les trois blocs sont là, dans le même ordre. | | |

## Limites connues

- Le nom du fichier n'est pas affiché après l'ajout : l'API ne le renvoie pas.
- L'empreinte est calculée avec le fichier entier en mémoire : un très gros fichier peut échouer sur un téléphone.
- Quitter la page abandonne l'envoi en cours.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.7e-file-blocks` | Claude | non jouée | Couvert par `apps/web/tests/fileBlocks.test.tsx` et `upload.test.ts` (API et stockage simulés) ; jamais essayé contre le vrai stockage |
