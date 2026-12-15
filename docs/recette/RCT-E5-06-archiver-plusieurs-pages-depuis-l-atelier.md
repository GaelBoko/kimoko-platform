# RCT-E5-06 — Archiver plusieurs pages depuis l'atelier

| | |
|---|---|
| Tâche | E5.9 (archivage groupé) |
| Version minimale | Front avec l'archivage groupé ; images `web` et `api` reconstruites, base migrée (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P3, H-07, INV-1 (affichage), INV-2, INV-11, ADR 0036 |

## Objectif

Choisir plusieurs pages dans l'atelier, relire leurs aperçus, les archiver en une fois, et comprendre ce qui s'est passé si l'archivage s'arrête.

## Scénario en bref

Tu es l'auteur d'un document en construction qui a quatre pages, `P1` à `P4`. `P2` n'a pas de source. Dans l'atelier, tu choisis plusieurs pages, Kimoko les contrôle (il signale `P2`), tu la retires du lot, tu relis les aperçus, puis tu archives les pages restantes en une fois. Pendant ce temps, une page est modifiée dans un autre onglet : elle est refusée alors que l'autre est archivée, et l'écran te permet de reprendre avec la page restante. L'étape 11 vérifie que le bouton n'apparaît ni pour un invité ni quand l'organisation désactive l'archivage groupé, et l'étape 12 la mise en page.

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

Déjà préparés sur la stack de recette : le document **« Recette E5-06, lot 19293 »**, avec les pages `P1` à `P4`. Chacune a un auteur et un bloc de texte sourcé, sauf `P2` dont le bloc n'a **pas** de source. Données fictives. Si ce document n'existe pas ou a déjà été archivé, demander de recréer les données : une page archivée ne se rejoue pas.

## Étapes

À chaque étape : faire ce qui est écrit dans « À faire », comparer avec « Ce que tu dois voir », puis écrire **OK** ou **KO** dans la colonne suivante. En cas de KO, noter dans « Observé » ce que tu vois à la place (message, capture d'écran).

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 0 | Se connecter en auteur (voir plus haut), cliquer sur « Mes documents », ouvrir le document **« Recette E5-06, lot 19293 »**. | L'atelier du document s'affiche, avec les pages `P1` à `P4`. | | |
| 1 | Cliquer sur **« Archiver plusieurs pages… »**. | Chaque page a une case à cocher. Les flèches de déplacement, les boutons « Supprimer » et l'ajout de page ont disparu. | | |
| 2 | Cocher `P4`, puis `P2`, puis `P1`. | « 3 pages choisies (20 au plus) ». | | |
| 3 | Cliquer sur **« Vérifier les 3 pages »**. | « Préparation de l'aperçu 1 sur 3… », puis `P2` est signalée comme sans source. Il n'y a pas de bouton pour archiver. | | |
| 4 | Sous `P2`, cliquer sur **« Retirer du lot »**. | Il reste deux pages prêtes, avec des numéros en pointillés, dans l'ordre `P1`, `P4`. | | |
| 5 | Cliquer sur le lien d'ouverture d'un aperçu (« Ouvrir l'aperçu… »). | Le PDF s'ouvre dans un nouvel onglet. | | |
| 6 | Cliquer sur **« Archiver définitivement 2 pages »** **sans** cocher la case de relecture. | Rien n'est archivé. Un message demande de cocher la case. | | |
| 7 | Ouvrir un **second onglet** de la même fenêtre, y ouvrir `P4` et la modifier (changer un texte, enregistrer). Revenir au premier onglet, cocher la case et archiver. | « 1 page archivée sur 2 ». `P1` a son numéro en trait plein. `P4` est signalée « Modifiée depuis son aperçu ». | | |
| 8 | Cliquer sur **« Reprendre avec la page restante »**, cocher la case, archiver. | « 1 page archivée ». Son numéro suit celui de `P1`. | | |
| 9 | Cliquer sur **« Sceau et citation »**. | La page archivée s'ouvre avec son sceau. | | |
| 10 | Revenir à l'atelier. | Seules `P2` et `P3` restent, sans cases à cocher. | | |
| 11 | **Invité** : se connecter avec le compte invité (fenêtre privée) et ouvrir le document. Puis, en auteur, avec le réglage `archiving.allow_bulk_archive` à `false` dans les paramètres de l'organisation. | Pas de bouton « Archiver plusieurs pages… » dans les deux cas. *Le réglage de l'organisation n'a pas d'écran : demander à un développeur de le changer, sinon noter « non jouée » pour cette moitié.* | | |
| 12 | Avec les outils du navigateur (touche F12, puis `Ctrl+Maj+M`), régler la largeur sur **375**, **768**, puis **1440** pixels, en thème clair puis sombre (réglage de Windows). Refaire un tour de la fenêtre d'archivage **au clavier seulement** (touche Tab). | Pas de barre de défilement horizontale. Au clavier, le focus reste dans la fenêtre ouverte, il ne s'en échappe pas. | | |

## Limites connues

- L'écran limite le lot à 20 pages (l'API en accepte 50).
- Contrôlé dans Chrome le 13/12/2026 par script (pile d'audit avec stockage) : étapes 1 à 12, sans écart après correction du focus. Parcours à la main non joué.

## Remise en état

Une page archivée ne se supprime pas : `make reset-dev` pour repartir de zéro.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 13/12/2026 | `0e7f23f` | Script Playwright (Claude) | OK, étapes 1 à 12 | Défauts trouvés puis corrigés : focus à l'ouverture et à la fermeture, noms accessibles des liens |
