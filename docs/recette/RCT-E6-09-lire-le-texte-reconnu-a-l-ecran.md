# RCT-E6-09 — Lire le texte reconnu d'une page archivée à l'écran

| | |
|---|---|
| Tâche | E6.5 (front) |
| Version minimale | Front de la branche `task/E6.5-front-text` ; back-end avec E6.5 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | INV-1 (le texte n'est pas le contenu scellé), INV-4, INV-5, ADR 0046 |

## Objectif

Lire, sur la page d'une page archivée, le texte reconnu par la machine et ses fichiers dérivés : moteur et qualité visibles, texte long affiché par tranches, liens de 60 s demandés au clic.

## Scénario en bref

Tu es l'auteur d'un document dont une page archivée contient une image (reconnue par OCR) et un PDF. Tu ouvres la page : sous le sceau, la section **« Texte reconnu »** présente chaque bloc avec le moteur utilisé, la qualité estimée et le texte. Un rappel indique que c'est une proposition de la machine : le contenu scellé reste l'original.

## Mots utilisés dans cette fiche

- **Texte reconnu** : le texte que la machine a lu dans un bloc (OCR d'une image, texte d'un PDF, transcription).
- **Dérivé** : un fichier fabriqué à partir de l'original (miniature, copie légère). L'original n'est jamais remplacé.
- **Lien de 60 s** : adresse temporaire d'un fichier ; elle cesse de marcher au bout d'une minute.

## Se connecter

Comme dans [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) : compte `author@dev.local`, mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement). Puis **« Mes documents »**.

## Prérequis

[RCT-E6-05](RCT-E6-05-miniatures-et-versions-legeres.md) jouée : une page archivée avec une image, un PDF et leurs dérivés. Un second document contenant une page en construction.

## Étapes

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir la page archivée depuis son document. | Sous le sceau et la citation, la section « Texte reconnu » avec un message « Proposition automatique de la machine… ». | | |
| 2 | Lire le bloc de l'image. | « Bloc 1 », « Moteur : » avec son nom et sa version, « Qualité estimée : … % ». Le texte lu s'affiche. | | |
| 3 | Lire un bloc sans rien à lire. | « Aucun texte reconnu pour ce bloc. » Pas de message d'erreur. | | |
| 4 | Cliquer sur « Afficher : Miniature (bloc 1) ». | La miniature s'affiche. Avant le clic, aucun fichier n'a été demandé. | | |
| 5 | Attendre plus d'une minute, puis regarder la miniature ou le lien. | Le bouton revient : un nouveau lien se demande en cliquant. | | |
| 6 | Cliquer sur « Ouvrir : Copie légère (bloc 2) ». | Un lien s'ouvre dans un nouvel onglet. | | |
| 7 | Ouvrir une page dont le texte dépasse 5 000 caractères. | Seule la première tranche s'affiche, avec « … caractères affichés sur … » ; « Afficher la suite » ajoute une tranche. | | |
| 8 | Ouvrir une page en construction. | La section « Texte reconnu » n'apparaît pas. | | |
| 9 | Contrôle au clavier : parcourir la section avec Tab. | Chaque bouton est atteint et son focus est visible. | | |

## Remise en état

Aucune : la fiche ne modifie rien.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
