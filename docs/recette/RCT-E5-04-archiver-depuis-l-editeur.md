# RCT-E5-04 — Archiver une page depuis l'éditeur

| | |
|---|---|
| Tâche | E5.9 |
| Version minimale | Front avec E5.9 ; images `web` et `api` reconstruites, base migrée (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P3, R5, INV-1 (affichage), INV-2, INV-11 |

## Objectif

Archiver une page depuis son éditeur : voir ce qui bloque, le régler, relire l'aperçu, confirmer, puis lire le sceau et la citation.

## Scénario en bref

Une page d'un document contient deux blocs de texte, dont un seul avec une source. L'auteur l'archive depuis son éditeur : il voit d'abord ce qui bloque (le bloc sans source), le règle ou l'accepte avec la mention « Non sourcé », relit l'aperçu PDF, puis confirme. La page devient archivée : numéro définitif, sceau, empreinte, citation. Les étapes 6 à 8 vérifient les garde-fous : case de relecture obligatoire, Échap qui annule, refus si la page a été modifiée depuis l'aperçu. L'étape 13 vérifie qu'elle reste scellée après rechargement, et la 14 qu'un invité ne peut pas archiver.

## Se connecter

1. Ouvrir l'application (en développement : `https://app.kimoko.localhost`) et cliquer sur **« Se connecter »**, en haut à droite.
2. Sur l'écran de connexion, saisir l'adresse et le mot de passe du compte, puis valider.
3. Dans le menu, cliquer sur **« Mes documents »**.

| Compte | Adresse | Mot de passe | Pour |
|---|---|---|---|
| Auteur | `author@dev.local` | `kimoko-dev-password` | toutes les étapes, sauf mention contraire |
| Contributeur invité | `guest@dev.local` | `kimoko-dev-password` | l'étape « invité » (membre de l'organisation ; à inviter d'abord sur le document, depuis ses invités) |

Comptes et mot de passe fictifs, valables sur la stack de développement seulement. Ouvrir une seconde session (invité) dans une fenêtre de navigation privée, pour ne pas perdre celle de l'auteur.

## Prérequis

Compte auteur. Un document en construction avec une page : titre, auteur renseigné, deux blocs de texte dont **un seul** avec une source. Données fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir la page, aller en bas, « Archiver… » | La fenêtre s'ouvre, « Préparation de l'aperçu… », numéro en pointillés. | | |
| 2 | Lire les contrôles | « 1 point à régler » ; « Sources · à corriger » ; lien « Aller au bloc 2 » ; pas de bouton d'archivage. | | |
| 3 | « Aller au bloc 2 » | La fenêtre se ferme, le focus est sur le bloc 2. | | |
| 4 | Rouvrir, cocher « Archiver quand même, avec la mention Non sourcé » | Nouveau contrôle, puis « Les 8 contrôles sont réussis ». | | |
| 5 | « Ouvrir l'aperçu » | Le PDF s'ouvre dans un nouvel onglet et montre le contenu de la page. | | |
| 6 | « Archiver définitivement » sans cocher « J'ai relu l'aperçu. » | Rien n'est archivé, un message demande de cocher la case. | | |
| 7 | Échap | La fenêtre se ferme, le focus revient sur « Archiver… », la page est toujours en construction. | | |
| 8 | Ouvrir la même page dans un second onglet et la modifier pendant que l'aperçu est ouvert dans le premier ; confirmer dans le premier | « La page a été modifiée depuis l'aperçu. Rien n'a été archivé. » ; « Refaire l'aperçu ». | | |
| 9 | Refaire l'aperçu, cocher, « Archiver définitivement » | « Page N archivée », numéro en trait plein, « Scellé », date, auteur, empreinte, citation. | | |
| 10 | « Afficher en entier », puis « Citer » | Empreinte complète ; la citation est copiée. | | |
| 11 | « Retour à l'atelier » | L'atelier s'affiche ; la page n'est plus parmi les brouillons. | | |
| 12 | 375, 768, 1440 px, au clavier seul | Pas de défilement horizontal ; le focus reste dans la fenêtre. | | |
| 13 | Revenir à l'adresse de la page archivée (historique du navigateur) et recharger | « Scellé », date, auteur, empreinte et citation ; pas de bouton « Archiver… » ; contenu non modifiable. | | |
| 14 | En contributeur invité, ouvrir une page en construction | La page est modifiable ; pas de bouton « Archiver… ». | | |

## Limites connues

- Une page de plus de 50 Mio est refusée à l'archivage, alors que ses fichiers ont pu être envoyés.
- Contrôle navigateur du 13/12/2026 : les 14 étapes jouées par script (Chrome, pile d'audit avec stockage), page de texte seul, sans fichier. Le parcours à la main n'a pas été fait.
- Une page de contrôle par largeur à l'étape 12 : le choix « Non sourcé » est enregistré sur la page, donc la case n'existe plus au second passage.

## Remise en état

Une page archivée ne se supprime pas : `make reset-dev` pour repartir de zéro.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 13/12/2026 | `726edbf` | Script Playwright (Claude) | OK, étapes 1 à 14 | Seul code d'erreur vu : 409 attendu à l'étape 8 ; aucun écart |
