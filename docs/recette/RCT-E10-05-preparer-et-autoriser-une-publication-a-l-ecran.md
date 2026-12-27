# RCT-E10-05 — Préparer et autoriser une publication à l'écran

| | |
|---|---|
| Tâche | E10.5a |
| Version minimale | `main` après fusion d'E10.5a |
| Durée | ~15 min |
| Règles vérifiées | INV-3, INV-12, R5, §10.1 (aucune action irréversible hors connexion), API-04 (`can`), ETag / `If-Match` |

## Objectif

Vérifier qu'un auteur prépare une demande de publication depuis l'écran du document : périmètre (tout le document ou une sélection), présentation sur le portail, déclaration, enregistrement, autorisation, abandon. Les blocs sacrés ou à accès restreint n'apparaissent jamais comme publiables, rien ne part hors connexion et une modification concurrente n'est jamais écrasée.

## Prérequis

- `make dev` démarré, `make seed` fait ; connexion en `author@dev.local`.
- Un document de l'auteur avec au moins trois pages archivées, dont une page contenant un bloc sans source et un bloc marqué « savoir sacré ».
- Un document encore en construction (aucune page archivée).
- Le détail des contrôles, la relance et la levée d'un doute relèvent d'E10.5b ; la publication effective d'E11.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir le document en construction | Aucun lien de publication, ou l'écran Publication affiche « Ce document n'a pas encore de page archivée ». | | |
| 2 | Ouvrir le document archivé | Encart « Préparer une publication » sous « Lire dans le temps » ; pas de décalage de la page à son arrivée. | | |
| 3 | Cliquer « Préparer une publication » | Écran « Publier « … » », état « En préparation » absent tant que rien n'est enregistré ; aucune demande créée (liste vide côté API). | | |
| 4 | Laisser « Tout le document », décocher une page | La page est marquée exclue ; la case « Inclure aussi les pages archivées plus tard » est visible. | | |
| 5 | Passer en « Une sélection », déplier la page aux blocs sensibles | Les blocs se chargent au dépliage ; le bloc sacré est un texte « Savoir sacré : jamais publié » avec un cadenas, sans case ; le bloc sans source porte « Non sourcé ». Décocher un bloc rend la case de la page « mixte ». La case « pages futures » disparaît avec une phrase d'explication. | | |
| 6 | Sans licence ni déclaration, cliquer « Autoriser la publication » | Rien n'est envoyé ; le focus va au champ Licence ; l'aide « Cochez la déclaration et choisissez une licence » est liée au bouton. | | |
| 7 | Saisir un titre public, choisir une licence, « Enregistrer sans autoriser » | « Demande enregistrée » ; l'URL porte `?request=` ; état « En préparation » ; résumé du périmètre et avertissements calculés par la plateforme (bloc sans source, blocs exclus d'office). | | |
| 8 | Dans un autre onglet, modifier la même demande par l'API (`PATCH` avec l'ETag courant), puis dans le premier onglet modifier le titre et enregistrer | Message « Cette demande a changé… » et « Recharger la demande » (412) ; après rechargement, la version de l'autre onglet s'affiche. | | |
| 9 | Couper le réseau (outils du navigateur), cliquer « Enregistrer », ouvrir « Abandonner » et confirmer, puis rétablir le réseau | Bandeau hors connexion ; boutons inactifs avec la raison ; dialogue d'abandon maintenu ouvert ; aucune requête d'écriture, ni hors connexion ni au retour du réseau. | | |
| 10 | Cocher la déclaration, « Autoriser la publication » | Dialogue récapitulatif (document, périmètre, exclus d'office, licence, téléchargement, déclaration version 2026-11) sans seconde case. | | |
| 11 | Confirmer | Envoi puis autorisation ; état « Contrôles en cours » annoncé ; l'écran se met à jour seul jusqu'à « Publiée » (en passant par « Prête ») ou « À corriger ». | | |
| 12 | Revenir au document | L'encart montre l'état de la demande et « Voir la demande de publication ». | | |
| 13 | Nouvelle demande, l'abandonner (en ligne) | État « Abandonnée » ; l'encart du document propose de nouveau « Préparer une publication ». | | |
| 14 | Ouvrir `…/publication?request=<identifiant inventé>` | « Cette demande est introuvable » sans rien révéler. | | |
| 15 | Écran à 375 px, thème sombre | État, prochaine étape et choix du mode visibles sans défiler (titre ordinaire) ; aucun débordement horizontal ; aucune erreur console. | | |
| 16 | Créer par l'API une demande dont le `scope` contient « document » et un bloc exclu (`{"type": "block", "block_id": …, "excluded": true}`), sans page nommée ; l'ouvrir, déplier « Blocs » de sa page, changer le titre public et enregistrer ; relire la demande par l'API | « Tout le document » choisi, case de la page « mixte », bloc décoché ; après l'enregistrement, le `scope` exclut toujours ce bloc (INV-3). | | |

## Remise en état

Abandonner les demandes créées si besoin, ou `make reset-dev`.

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 23/12/2026 | task/E10.5a-publication-request | non jouée | Écrite avec la tâche. Parcours contrôlés en navigateur avec des réponses de publication simulées (la stack locale n'avait pas le back E10) ; à jouer sur `make dev` à jour. |
| 27/12/2026 | task/E11.6d-e2e-portal | non jouée | Étape 11 : l'écran suit la demande jusqu'à « Publiée ». Corrigé aussi : « Une sélection » était refusée par l'API (`DOCUMENT_ITEM_REQUIRED`). Sélection, blocs exclus et autorisation joués par `p8-p9-portal.spec.ts`, OK. |
| 27/12/2026 | task/E10.5d-keep-excluded-blocks | non jouée | Étape 16 ajoutée : l'écran perdait les blocs exclus d'une telle demande. Couvert par `publicationBlocksOut.test.tsx` (Vitest). |
