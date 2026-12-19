# RCT-E7-08 — Importer un fichier depuis l'application

| | |
|---|---|
| Tâche | E7.4 (front) |
| Version minimale | Front de la branche `task/E7.4-front-import` ; back-end avec E7.3c ; images `web`, `api`, `worker-default` et `worker-ingest` reconstruites (`make dev`) |
| Durée | ~30 min |
| Règles vérifiées | P4, R12, R13, DOM-10, INV-1, INV-5, INV-12, H-39 |

## Objectif

Importer un fichier de A à Z depuis l'écran : le téléverser, suivre sa conversion, relire les pages une par une, puis accepter l'import (pages archivées) ou le rejeter.

## Scénario en bref

Tu es l'auteur Ben. Tu importes un fichier DOCX de 3 pages dans un nouveau document : Kimoko le vérifie, le convertit en pages, puis te laisse relire chaque page (titre, date, sensibilité). Quand tout est relu, tu acceptes : les pages sont archivées une à une, dans l'ordre du fichier. Un second import, rejeté, montre que rien n'est archivé. Les dernières étapes vérifient les refus (pages non relues, import déjà en cours, hors connexion).

## Mots utilisés dans cette fiche

- **Import** : le travail qui transforme un fichier en pages à archiver. Il passe par « conversion », « revue », puis « accepté » ou « rejeté ».
- **Revue** : l'étape où tu relis chaque page avant qu'elle ne soit archivée.
- **Relue** : une page que tu as marquée comme vérifiée. Si tu la modifies, la marque tombe et il faut la remettre.
- **Non sourcé** : mention d'une page sans source. Pour un import, tu l'acceptes une seule fois pour toutes les pages.
- **Lien de 60 s** : l'adresse temporaire d'une miniature ; elle est redemandée à chaque affichage.

## Se connecter

Comme dans [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) : compte `author@dev.local`, mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement). Puis **« Mes documents »**.

## Prérequis

- `make dev`, `make seed`, `worker-default` et `worker-ingest` démarrés.
- Un fichier DOCX fictif de 3 pages (par exemple « fonds-fictif.docx »), un second fichier fictif sans macros, et un DOCX contenant une macro pour l'étape 4.
- Un document en construction de Ben (« Mouyondzi » du seed) pour l'étape 15.

## Étapes

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Dans « Mes documents », cliquer sur « Importer un fichier ». | L'écran « Importer un fichier » : titre du nouveau document, description, choix du fichier. | | |
| 2 | Saisir « Fonds fictif », choisir le DOCX de 3 pages, cliquer sur « Envoyer et convertir ». | Les étapes de l'envoi (empreinte, envoi, vérification), puis l'écran de l'import : « Conversion en cours… » avec une barre sans valeur. | | |
| 3 | Attendre la fin de la conversion (sans recharger). | L'écran passe seul à « Revue des pages » : 3 pages avec miniatures, « 0 page relue sur 3 ». | | |
| 4 | Importer le DOCX avec macro (étapes 1 et 2). | L'import échoue : « Le fichier contient des macros : il est refusé par sécurité. » et « Pour réessayer, créez un nouvel import. » | | |
| 5 | Dans la revue, ouvrir la page 2. | Le formulaire de la page : titre « Fonds fictif — page 2 » en italique avec « Titre proposé par Kimoko… », date « non datée », sensibilité « Aucune ». | | |
| 6 | Changer le titre en « Lettre du 3 mars », la date en précision « Jour » 1958-03-03, la sensibilité en « Données personnelles », cocher « J'ai relu cette page », enregistrer. | La page 2 passe à « Relue » ; « 1 page relue sur 3 ». Le titre n'est plus en italique. | | |
| 7 | Modifier de nouveau le titre de la page 2 sans cocher la case, enregistrer. | La page 2 repasse à « À relire » (H-39). | | |
| 8 | Regarder la liste des sensibilités. | Aucune option « Sacré » (un savoir sacré ne s'importe jamais). | | |
| 9 | Cliquer sur « Accepter l'import… » alors que toutes les pages ne sont pas relues. | Une confirmation s'ouvre ; après « Accepter et archiver », un message dit que toutes les pages doivent être relues, avec « Pages concernées : … ». Rien n'est archivé. | | |
| 10 | Marquer les pages 1 et 3 relues (case cochée, enregistrer), puis remettre la page 2 relue. Essayer aussi « Personne identifiable » sur la page 1 avant d'accepter (étape 11), puis la remettre à « Aucune ». | « 3 pages relues sur 3 ». Avec « Personne identifiable » (ou « Savoir communautaire »), l'acceptation est refusée (consentement requis), avec « Pages concernées : 1 ». | |  |
| 11 | Cocher « J'accepte que ces pages soient archivées « Non sourcé » », cliquer sur « Accepter l'import… ». | Une confirmation rappelle que l'action est irréversible. | | |
| 12 | Confirmer par « Accepter et archiver ». | L'écran passe à « Archivage des pages en cours : 0 sur 3 », puis le compteur monte seul jusqu'à « Import accepté : les pages sont archivées. » | | |
| 13 | Cliquer sur « Voir le document ». | Trois pages archivées, numéros 1, 2, 3 dans l'ordre du fichier, cadenas et empreinte ; la page 2 porte le titre relu. | | |
| 14 | Lancer un nouvel import (« Importer un fichier »), arriver à la revue, cliquer sur « Rejeter l'import… » puis confirmer. | « Import rejeté : aucune page n'a été archivée. » Le document de cet import reste « en construction », sans page. | | |
| 15 | Ouvrir « Mouyondzi », cliquer sur « Importer un fichier dans ce document », choisir un fichier, envoyer. | Pas de champ de titre ; l'import démarre et ses pages, une fois acceptées, s'ajoutent à la fin du document. | | |
| 16 | Pendant cet import, relancer un autre import sur le même document. | Le message « Un import est déjà en cours pour ce document ». | | |
| 17 | Sur un document scellé, chercher « Importer un fichier dans ce document ». | Le lien n'est pas proposé. | | |
| 18 | Couper le réseau (mode avion) dans la revue, puis essayer « Accepter l'import… » et « Rejeter l'import… ». | Les deux boutons sont inactifs, le message « Vous êtes hors connexion… » est affiché, aucune confirmation ne s'ouvre. Au retour du réseau, ils se réactivent. | | |
| 19 | Hors connexion, ouvrir « Importer un fichier » et choisir un fichier. | Le bouton « Envoyer et convertir » est inactif, avec le message qui explique qu'un import lance un traitement sur le serveur. | | |
| 20 | Se connecter avec un autre auteur (Ada) et ouvrir l'adresse de l'import de Ben. | « Cet import ou ce document est introuvable. » (jamais « pas à vous »). | | |
| 21 | Au clavier, parcourir la revue avec Tab. | Chaque miniature, champ et bouton est atteint, le focus est visible ; les confirmations rendent le focus au bouton qui les a ouvertes. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 19/12/2026 | task/E7.4-front-import | | non jouée | Écrite avec la tâche ; couverte par `tests/imports.test.tsx`. |
