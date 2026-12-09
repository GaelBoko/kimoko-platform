# RCT-E4-15 — « Éditeur de page » : fichier refusé, envoi interrompu

| | |
|---|---|
| Tâche | E4.7e |
| Version minimale | `epic/E4-front` après fusion d'E4.7e ; `api`, `worker` et `web` reconstruits (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | SEC-07, INV-11, H-24 |

## Objectif

Vérifier qu'un fichier refusé n'entre pas dans la page et qu'une coupure n'oblige pas à tout renvoyer.

## Prérequis

[RCT-E4-11](RCT-E4-11-atelier.md) jouée : une page en construction de `author@dev.local`. Stockage, antivirus et `worker` démarrés. Fichiers **fictifs** seulement.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Renommer un fichier texte en `faux.png` et l'envoyer | « Fichier refusé : son contenu ne correspond pas à un type autorisé. » Aucun bloc ajouté ; « Choisir un autre fichier ». | | |
| 2 | Envoyer le fichier de test antivirus EICAR renommé en `.pdf` | Le fichier est refusé et aucun bloc n'est ajouté. Noter le message affiché. | | |
| 3 | Choisir un fichier `.docx` (en forçant « Tous les fichiers ») | « Ce type de fichier n'est pas accepté. » ; pas de « Reprendre l'envoi ». | | |
| 4 | Envoyer un PDF de plus de 20 Mo, couper le réseau pendant « 2 sur 3 » | « L'envoi s'est interrompu… » avec « Reprendre l'envoi » et « Abandonner ». | | |
| 5 | Rétablir le réseau, « Reprendre l'envoi » | L'envoi repart de la taille déjà envoyée, puis le bloc est ajouté une seule fois. | | |
| 6 | Relancer un envoi, « Annuler l'envoi » | Le formulaire revient vide, aucun bloc ajouté. | | |

## Limites connues

- La reprise n'est possible que tant que la page reste ouverte.
- Si la page a été modifiée ailleurs pendant l'envoi, l'ajout est refusé et recharger oblige à renvoyer le fichier.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 07/12/2026 | `task/E4.7e-file-blocks` | Claude | non jouée | Couvert par `apps/web/tests/fileBlocks.test.tsx` et `upload.test.ts` (API et stockage simulés) ; jamais essayé contre le vrai stockage |
