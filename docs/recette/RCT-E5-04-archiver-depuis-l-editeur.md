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

Tu es l'auteur d'un document. Une de ses pages contient deux blocs de texte, dont un seul a une source. Tu l'archives depuis son éditeur : Kimoko te montre d'abord ce qui bloque (le bloc sans source), tu choisis de l'accepter avec la mention « Non sourcé », tu relis l'aperçu PDF, puis tu confirmes. La page devient archivée : numéro définitif, sceau, empreinte, citation. Les étapes 6 à 8 vérifient les garde-fous (case de relecture obligatoire, Échap qui annule, refus si la page a changé depuis l'aperçu). L'étape 13 vérifie que la page reste scellée après rechargement, et la 14 qu'un invité ne peut pas archiver.

## Mots utilisés dans cette fiche

- **Archiver** : figer une page pour toujours. Elle devient « scellée » : on ne peut plus la modifier ni la supprimer.
- **Aperçu** : un PDF qui montre exactement ce qui sera archivé.
- **Contrôles** : vérifications automatiques faites avant l'archivage (auteur renseigné, sources, etc.).
- **Atelier** : l'écran d'un document, qui liste ses pages. On l'ouvre depuis « Mes documents ».
- **Focus** : l'élément actif au clavier (bouton, champ, bloc), reconnaissable à son contour visible.
- **Empreinte** : une longue suite de caractères qui prouve que la page n'a pas changé depuis l'archivage.
- **Citation** : le texte à copier pour citer la page archivée.

## Se connecter

1. Ouvrir la fenêtre de navigateur préparée pour la recette (elle pointe vers `https://app.kimoko.localhost`) et cliquer sur **« Se connecter »**, en haut à droite.
2. Saisir l'adresse et le mot de passe du compte, puis valider.
3. Dans le menu, cliquer sur **« Mes documents »**.

| Compte | Adresse | Mot de passe | Pour |
|---|---|---|---|
| Auteur | `author@dev.local` | `kimoko-dev-password` | toutes les étapes, sauf mention contraire |
| Contributeur invité | `guest@dev.local` | `kimoko-dev-password` | l'étape « invité » : le compte est membre de l'organisation, mais il faut d'abord l'inviter sur le document (écran du document, rubrique des invités). Ouvrir sa session dans une fenêtre de navigation privée pour garder celle de l'auteur. |

Comptes et mot de passe fictifs, valables sur la stack de développement seulement.

## Prérequis

Déjà préparés sur la stack de recette : le document **« Recette E5-04, éditeur 19293 »**, qui contient la page **« Page à archiver »** (auteur renseigné, deux blocs de texte dont **un seul** avec une source). Données fictives. Si ce document n'existe pas ou a déjà été archivé, demander de recréer les données : une page archivée ne se rejoue pas.

## Étapes

À chaque étape : faire ce qui est écrit dans « À faire », comparer avec « Ce que tu dois voir », puis écrire **OK** ou **KO** dans la colonne suivante. En cas de KO, noter dans « Observé » ce que tu vois à la place (message, capture d'écran).

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 0 | Se connecter en auteur (voir plus haut), cliquer sur « Mes documents », ouvrir le document **« Recette E5-04, éditeur 19293 »**, puis cliquer sur la page **« Page à archiver »**. | L'éditeur de la page s'affiche, avec ses deux blocs de texte. | | |
| 1 | Descendre tout en bas de la page et cliquer sur le bouton **« Archiver… »**. | Une fenêtre s'ouvre. Elle affiche « Préparation de l'aperçu… » et un numéro de page en pointillés (le numéro définitif n'est pas encore attribué). | | |
| 2 | Attendre la fin du chargement et lire les contrôles dans la fenêtre. | « 1 point à régler » ; une ligne « Sources · à corriger » ; un lien « Aller au bloc 2 ». Il n'y a **pas** de bouton pour archiver : c'est normal, la page est bloquée. | | |
| 3 | Cliquer sur le lien **« Aller au bloc 2 »**. | La fenêtre se ferme. Le focus (contour visible) est sur le bloc 2. | | |
| 4 | Cliquer de nouveau sur « Archiver… », puis cocher **« Archiver quand même, avec la mention Non sourcé »**. | Les contrôles se relancent, puis « Les 8 contrôles sont réussis ». | | |
| 5 | Cliquer sur **« Ouvrir l'aperçu »**. Revenir ensuite à l'onglet de l'application. | Un nouvel onglet s'ouvre avec un PDF qui montre le contenu de la page. | | |
| 6 | Cliquer sur **« Archiver définitivement »** **sans** avoir coché « J'ai relu l'aperçu ». | Rien n'est archivé. Un message demande de cocher la case. | | |
| 7 | Appuyer sur la touche **Échap**. | La fenêtre se ferme. Le focus revient sur le bouton « Archiver… ». La page est toujours en construction (elle n'est pas archivée). | | |
| 8 | Rouvrir « Archiver… » pour avoir l'aperçu prêt. Ouvrir la **même page dans un second onglet** de la même fenêtre, modifier un texte et enregistrer. Revenir au premier onglet, cocher « J'ai relu l'aperçu » et cliquer sur « Archiver définitivement ». | « La page a été modifiée depuis l'aperçu. Rien n'a été archivé. » et un bouton « Refaire l'aperçu ». | | |
| 9 | Cliquer sur **« Refaire l'aperçu »**, cocher « J'ai relu l'aperçu », puis cliquer sur « Archiver définitivement ». | « Page N archivée », avec le numéro en trait plein. Tu vois aussi « Scellé », la date, l'auteur, l'empreinte et la citation. | | |
| 10 | Cliquer sur **« Afficher en entier »** (empreinte), puis sur **« Citer »**. | L'empreinte complète s'affiche. La citation est copiée (la coller dans un champ de texte pour vérifier). | | |
| 11 | Cliquer sur **« Retour à l'atelier »**. | L'atelier du document s'affiche. La page n'est plus parmi les brouillons. | | |
| 12 | Rouvrir la page archivée. Avec les outils du navigateur (touche F12, puis `Ctrl+Maj+M` pour l'affichage mobile), régler la largeur sur **375**, puis **768**, puis **1440** pixels. Refaire un tour de l'écran **au clavier seulement** (touche Tab). | Pas de barre de défilement horizontale, à aucune largeur. Au clavier, le focus reste dans la fenêtre ouverte, il ne s'en échappe pas. | | |
| 13 | Revenir à l'adresse de la page archivée (flèche « précédent » du navigateur) et recharger la page (F5). | « Scellé », la date, l'auteur, l'empreinte et la citation s'affichent. Il n'y a pas de bouton « Archiver… ». Le contenu n'est pas modifiable. | | |
| 14 | Se connecter avec le compte **invité** (fenêtre privée) et ouvrir une page **en construction** d'un document où il est invité. | La page est modifiable. Il n'y a pas de bouton « Archiver… ». | | |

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
