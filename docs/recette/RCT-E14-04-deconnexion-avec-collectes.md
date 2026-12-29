# RCT-E14-04 — Se déconnecter d'un appareil qui garde des collectes

| | |
|---|---|
| Tâche | E14.2 (E14.2a) |
| Version minimale | `task/E14.2-logout-warning` |
| Durée | ~15 min |
| Règles vérifiées | SEC-17, H-16, SECURITY_MODEL §16 |

## Objectif

Vérifier que la déconnexion efface les données gardées sur l'appareil, jamais sans prévenir s'il
reste des collectes non envoyées, et qu'elle n'efface rien quand elle ne peut pas aboutir.

## Ce que cette version ne couvre pas

- **Aucun écran ne crée de collecte avant E14.2b.** Les étapes marquées « à jouer avec E14.2b » ne
  peuvent pas être jouées d'ici là ; leur comportement est couvert par les tests automatiques.
- L'effacement refusé par le navigateur et la base locale illisible ne se provoquent pas à la main :
  tests automatiques seulement.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) et [RCT-E1-02](RCT-E1-02-amorcer-installation.md).
- Stack démarrée depuis cette version : `make dev`, puis `make migrate` et `make seed`.
- **Chrome** ou **Edge**, fenêtre **normale**, un seul onglet Kimoko ouvert, et un terminal.

## Données

Application `https://app.kimoko.localhost/`, compte `author@dev.local`, mot de passe
`kimoko-dev-password`. « **Hors ligne** » : F12 → **Réseau** → *Offline*. « **Base locale** » : F12 →
**Application** → **IndexedDB** ; actualiser cette liste avant de la lire.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Se connecter, puis ouvrir la **base locale** | Une base `kimoko` ; sa table `device` contient une ligne avec `userId` et `organizationId`, sans jeton ni adresse e-mail. Les autres tables sont vides. | | |
| 2 | **Hors ligne**, cliquer **Se déconnecter** | Rien ne se passe : « Vous êtes hors connexion : reconnectez-vous au réseau pour vous déconnecter. » La base `kimoko` est toujours là. | | |
| 3 | Rétablir le réseau. Dans le terminal : `docker stop kimoko-keycloak-1`. Cliquer **Se déconnecter** et attendre jusqu'à 10 secondes | « Le service de connexion ne répond toujours pas. » On reste connecté, et la base `kimoko` garde sa ligne `device`. | | |
| 4 | `docker start kimoko-keycloak-1`, attendre qu'il soit `healthy` (`docker ps`), puis cliquer **Se déconnecter** | Aucun avertissement. Écran **Se connecter**. La table `device` n'a plus de ligne (la base peut avoir été recréée, vide). | | |
| 5 | **À jouer avec E14.2b.** Se connecter, créer deux collectes sans les envoyer, cliquer **Se déconnecter** | « Des collectes ne sont pas envoyées », « Cet appareil garde 2 documents collectés qui ne sont pas envoyés à Kimoko. Si vous vous déconnectez, ils sont effacés définitivement : il n'en existe pas d'autre copie. » | | |
| 6 | **À jouer avec E14.2b.** Au clavier seul : Entrée sur **Revenir**, puis rouvrir et appuyer sur Échap | La fenêtre se ferme, le focus revient sur **Se déconnecter**, les deux collectes sont intactes. | | |
| 7 | **À jouer avec E14.2b.** Laisser expirer la session sans se déconnecter, puis se reconnecter avec le même compte | Les deux collectes sont toujours là : l'expiration n'efface rien. | | |
| 8 | **À jouer avec E14.2b.** Après une session expirée, se connecter avec un **autre** compte, puis cliquer **Se déconnecter** | Le texte ajoute : « Certaines ont été saisies par une autre personne sur cet appareil : elles seront effacées aussi. » Rien d'autre n'est dit de ces collectes. | | |
| 9 | **À jouer avec E14.2b.** À 375 px, rouvrir l'avertissement puis cliquer **Effacer et se déconnecter** | Texte lisible, boutons faciles à toucher, aucun défilement horizontal. Écran **Se connecter** ; à la reconnexion, aucune collecte. | | |

## Remise en état

- Rétablir le réseau et vérifier que `kimoko-keycloak-1` tourne (`docker ps`).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 28/12/2026 | task/E14.2-logout-warning | | non jouée | Écrite avec la tâche ; étapes 5 à 9 à jouer avec E14.2b. |
