# RCT-E4-22 — « Mes documents » présenté en registre

| | |
|---|---|
| Tâche | F3 |
| Version minimale | `epic/E4-front` après fusion de F3 ; image `web` reconstruite (`make dev`) |
| Durée | ~15 min |
| Règles vérifiées | P1, INV-4 (filtres appliqués par l'API) |

## Objectif

La liste des documents se lit comme un registre, sur ordinateur et sur téléphone, en clair comme en sombre, et chaque situation (vide, aucun résultat, panne) dit quoi faire.

## Prérequis

[RCT-E4-10](RCT-E4-10-mes-documents.md) jouée : au moins deux documents du compte A, dont un à « Accès restreint ».

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | « Mes documents » | Barre sombre en haut. Dans la marge de chaque ligne, jour et mois de la dernière modification ; état souligné ; « Accès restreint » sur le document concerné ; pas de « Vous en êtes l'auteur ». | | |
| 2 | « Trier par » : « Créés récemment » | La date en marge devient celle de la création. | | |
| 3 | « Afficher » : « Tous les lisibles » | « Vous en êtes l'auteur » apparaît sur vos documents. | | |
| 4 | « Nouveau document », saisir un titre, « Fermer », puis rouvrir | Le curseur est dans « Titre » à l'ouverture ; la saisie est conservée ; sans titre, « Créer le document » est inactif et dit pourquoi. | | |
| 5 | Chercher un mot absent, puis « Effacer les filtres » | « Aucun document ne correspond à ces filtres. » ; la liste revient et le champ de recherche se vide. | | |
| 6 | Se connecter avec un compte sans document | « Vous n'avez pas encore de document. Choisissez « Nouveau document ». » | | |
| 7 | Arrêter l'API (`docker compose stop api`), changer de tri | « Les documents n'ont pas pu être chargés… » avec « Réessayer » ; après redémarrage, la liste revient. | | |
| 8 | Sur un téléphone (ou à 375 px de large) | Aucun défilement horizontal ; filtres sur plusieurs lignes ; l'adresse e-mail disparaît de la barre, « Se déconnecter » reste. | | |
| 9 | Passer le système en mode sombre | Texte lisible partout, barre et listes déroulantes comprises. | | |
| 10 | Parcourir l'écran au clavier seul (Tab, Entrée) | Chaque commande est atteinte et son contour de focus est visible, aussi dans la barre sombre. | | |

## Limites connues

- Le nom de l'auteur d'un document d'autrui n'est pas affiché : l'API ne le donne pas.
- La recherche tient compte des accents et de ɛ/ɔ : « Mosaka » ne trouve pas « Mɔsaka ».
- « Scellé » n'indique ni date ni empreinte (l'API ne les donne pas dans la liste) ; aucun document ne peut encore être scellé depuis l'application.

## Remise en état

`make reset-dev` si besoin.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | `task/front-F3-my-documents` | Claude | non jouée | Écran capturé et mesuré sur une pile jetable ; couvert par `apps/web/tests/documentsRegister.test.tsx` |
