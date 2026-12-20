# RCT-E9-02 — Rechercher dans mes archives depuis l'application

| | |
|---|---|
| Tâche | E9.3 (front) |
| Version minimale | Front de la branche `task/E9.3-search-screen` ; back-end avec E9.2 ; images `web` et `api` reconstruites (`make dev`) |
| Durée | ~20 min |
| Règles vérifiées | R1, R21, H-21, INV-4, INV-5, INV-9, DEP-10, SEC-06 |

## Objectif

Chercher un mot depuis l'écran « Recherche », lire l'extrait surligné et la citation, ouvrir la page au bon passage, et constater qu'on ne voit jamais ce qu'on n'a pas le droit de lire.

## Scénario en bref

Tu es l'auteur Ben. Tu as le document « Mouyondzi » (visibilité de l'organisation) avec une page archivée « Le marché » dont le texte reconnu contient « Les marchés se tenaient chaque samedi à l'école du village. », et un brouillon contenant le mot `canarie9`. Tu cherches, tu ouvres, puis tu refais la recherche avec Ada, autre auteur de la même organisation.

## Mots utilisés dans cette fiche

- **Passage** : les mots trouvés dans le texte d'un bloc, surlignés.
- **Environ N résultats** : une estimation faite dans tes droits, pas un compte exact.

## Se connecter

Comme dans [RCT-E5-04](RCT-E5-04-archiver-depuis-l-editeur.md) : compte `author@dev.local`, mot de passe `kimoko-dev-password` (fictifs, stack de développement seulement). Puis **« Recherche »** dans le menu.

## Prérequis

- `make dev`, `make seed`, et les contenus décrits ci-dessus (voir [RCT-E9-01](RCT-E9-01-rechercher-dans-mes-archives.md)).
- Un second compte, Ada, membre de la même organisation.

## Étapes

| N° | À faire | Ce que tu dois voir | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir « Recherche ». | Champ, filtres (document, période, type de bloc, pages) et une invite à saisir un mot. Aucune requête n'est partie. | | |
| 2 | Chercher `marché`, « Rechercher ». | « Environ 1 résultat » (annoncé). Une entrée : « Mouyondzi · Page N · Le marché », extrait avec « marchés » surligné et souligné, citation « Mouyondzi, page N, archivée le JJ/MM/AAAA ». | | |
| 3 | Chercher `ECOLE`, puis `marches`. | La même page à chaque fois. | | |
| 4 | Cliquer sur le résultat de `marché`. | La page s'ouvre ; dans « Texte reconnu », « marchés » est surligné et reçoit le focus ; la vue est amenée dessus. | | |
| 5 | Revenir, chercher `canarie9`. | « Aucune page ne correspond » (le brouillon n'est pas dans « Archivées »). | | |
| 6 | Choisir « Mes brouillons », chercher `canarie9`. | Le brouillon : « Brouillon » à la place du numéro, ni citation ni cadenas. | | |
| 7 | L'ouvrir. | Au-dessus du champ de saisie du bloc : « Passage trouvé » avec le mot surligné. | | |
| 8 | Filtrer sur un document, une période qui ne chevauche pas la page, puis un type « Image ». | Chaque filtre réduit ou vide la liste ; l'adresse de la page change (`q` et filtres y figurent). | | |
| 9 | Chercher un mot très fréquent ; « Charger la suite ». | La suite s'ajoute sans doublon ; « Environ N résultats » ne change pas. | | |
| 10 | Changer le mot après avoir chargé la suite. | La liste repart du début (aucun curseur réutilisé). | | |
| 11 | Avec Ada : `canarie9`, « Archivées et brouillons ». | Aucun résultat : brouillon d'autrui invisible. `marché` : la page de Ben apparaît (H-21). | | |
| 12 | Au clavier : Tab jusqu'au champ, Entrée ; Tab jusqu'à un résultat, Entrée. | Focus visible ; la page s'ouvre au passage. | | |
| 13 | Compte archiviste ou administrateur sans second facteur : chercher. | Le bandeau du second facteur ; aucun message d'erreur de recherche. | | |
| 14 | Console du navigateur, journaux de l'API. | Aucune trace du mot cherché. | | |

## Remise en état

`make reset-dev` (jamais en dehors du développement).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 20/12/2026 | task/E9.3-search-screen | | non jouée | Écrite avec la tâche ; couverte par `tests/search.test.tsx`, `tests/searchPassages.test.ts` et `e2e/tests/p10-search.spec.ts`. |
