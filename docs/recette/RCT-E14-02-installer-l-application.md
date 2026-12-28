# RCT-E14-02 — Installer l'application et la mettre à jour

| | |
|---|---|
| Tâche | E14.1 (E14.1a) |
| Version minimale | `task/E14.1-installable-app` |
| Durée | ~45 min |
| Règles vérifiées | H-16, INV-5, INV-9, ARCHITECTURE §16.2, SECURITY_MODEL §16 |

## Objectif

Vérifier que Kimoko s'installe comme une application, que seuls les fichiers de l'application sont
gardés sur le poste, et qu'une nouvelle version n'est jamais appliquée sans votre accord.

## Ce que cette version ne couvre pas

- Ouvrir l'application sans réseau : voir
  [RCT-E14-03](RCT-E14-03-ouvrir-l-application-sans-reseau.md).
- Les brouillons hors connexion (E14.2).
- L'icône (« K » blanc sur fond latérite) est **provisoire**.
- **Téléphone** : un téléphone n'atteint pas `kimoko.localhost`. Les gestes Android et iPhone
  seront joués quand un serveur de test avec un vrai certificat existera.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md), **y compris les étapes 5 à 7** (certificat local approuvé :
  sans cela l'application ne peut pas s'installer), et [RCT-E1-02](RCT-E1-02-amorcer-installation.md).
- Stack démarrée depuis cette version : `make dev`, puis `make migrate` et `make seed`.
- **Chrome** ou **Edge**, dans une fenêtre **normale** (la navigation privée ne permet pas
  d'installer), idéalement avec un profil de navigateur réservé aux essais.
- Un terminal à la racine du dépôt et un éditeur de texte.

## Données

Application `https://app.kimoko.localhost/`, compte `author@dev.local`, mot de passe
`kimoko-dev-password`.

« **Publier une nouvelle version** » (utilisé par plusieurs étapes) :

1. Dans `frontend/packages/i18n/locales/fr.json`, chercher la section `"documents"` et ajouter
   « (essai 1) » à son `"title": "Mes documents"` (puis « essai 2 », « essai 3 » les fois suivantes).
2. Reconstruire et relancer le seul conteneur `kimoko-web`, et attendre la fin de la commande :

```
docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml up -d --build --wait --no-deps web
```

3. Dans le navigateur : F12 → **Application** → **Service workers** → **Update**.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ouvrir l'application | Aucun avertissement de certificat. | | |
| 2 | Se connecter, puis F12 → **Application** → **Service workers** | `sw.js` est « activated and is running ». | | |
| 3 | F12 → **Application** → **Manifest** | Nom « Kimoko », icône « K » blanc sur fond latérite. Aucun bouton « Installer » dans l'application elle-même. | | |
| 4 | Créer un document, y ajouter une page avec une image, l'ouvrir. Puis **Application** → **Cache storage** (Stockage du cache) : lire toutes les entrées | Seulement l'application : `js`, `css`, `html`, polices, icônes, manifeste. **Aucune** adresse contenant `/api`, aucune adresse `files.kimoko.localhost`, aucun fichier de document. | | |
| 5 | Cliquer l'icône d'installation de la barre d'adresse, confirmer | Kimoko s'ouvre dans sa propre fenêtre, avec son nom et son icône. Refermer cette fenêtre. | | |
| 6 | Ouvrir deux onglets (A et B), connectés. **Publier une nouvelle version**, Update fait dans A. Attendre 1 minute sans rien cliquer | Aucun rechargement, aucun bandeau : l'écran ne bouge pas. | | |
| 7 | Dans A, changer d'écran (vers **Recherche**, par exemple) | Bandeau « Une nouvelle version de Kimoko est prête. » avec **Mettre à jour** et **Plus tard**. | | |
| 8 | Cliquer **Mettre à jour** | Boîte « Recharger l'application ? » : « Ce qui n'est pas enregistré sera perdu, et un envoi en cours sera interrompu. Vous devrez peut-être vous reconnecter, puis vous reviendrez à cet écran. » Boutons **Annuler** et **Recharger**. | | |
| 9 | Cliquer **Annuler** | La boîte se ferme ; rien n'est rechargé, le bandeau reste. | | |
| 10 | F12 → **Réseau** → **Hors ligne**. **Mettre à jour**, puis **Recharger** | Rechargement bloqué : « Vous êtes hors connexion : reconnectez-vous au réseau pour mettre à jour. » | | |
| 11 | Remettre le réseau, puis **Recharger** | L'onglet A se recharge et revient au même écran (après reconnexion si demandée). **Mes documents** porte « (essai 1) ». L'onglet B ne s'est **pas** rechargé. | | |
| 12 | Dans B, changer d'écran | « Kimoko a été mis à jour dans un autre onglet. Rechargez cette page pour continuer. » avec **Recharger** et **Plus tard**. **Recharger**, puis confirmer : B affiche la nouvelle version. | | |
| 13 | Fermer B. Dans A, recharger (F5), se reconnecter si demandé, aller sur **Mes documents** sans ouvrir de document. **Publier une nouvelle version** sans faire Update. Cocher **Réseau** → **Désactiver le cache**, puis **Application** → **Cache storage** : supprimer les caches. Ouvrir un document | Titre « Cet écran n'a pas pu être chargé », puis « Rechargez l'application pour l'ouvrir. » avec **Recharger**. Aucun rechargement automatique. | | |
| 14 | Cliquer **Recharger**, puis décocher **Désactiver le cache** | L'application revient (reconnexion si demandée) et le document s'ouvre. Le bandeau de nouvelle version peut s'afficher : cliquer **Mettre à jour**, puis **Recharger**. | | |
| 15 | F12 → mode appareil, **375 px**. **Publier une nouvelle version**, puis changer d'écran | Bandeau et boîte lisibles, boutons faciles à toucher, sans défilement horizontal. | | |
| 16 | Au **clavier seul** (Tab, Maj+Tab, Entrée, Échap) : atteindre **Mettre à jour**, ouvrir la boîte, **Annuler**, puis **Plus tard** | Chaque bouton s'atteint avec un focus visible ; la boîte retient le focus. **Plus tard** ferme le bandeau sans rien recharger. | | |

## À jouer plus tard, sur un serveur de test avec un vrai certificat

| Appareil | Geste | Résultat attendu | OK/KO |
|---|---|---|---|
| Android, Chrome | Menu **⋮** → **Installer l'application** (ou **Ajouter à l'écran d'accueil**) | Icône Kimoko sur l'écran d'accueil ; ouverture sans barre d'adresse. | |
| iPhone, Safari | **Partager** → **Sur l'écran d'accueil** | Icône Kimoko sur l'écran d'accueil. | |

Hors essais, l'application cherche une nouvelle version à son ouverture ou rechargement, et au
retour sur l'onglet, au plus une fois par heure.

## Remise en état

- Annuler à la main les « (essai …) » dans `fr.json` (`git diff` ne doit plus les montrer), puis
  relancer la commande de reconstruction du conteneur `web`.
- Désinstaller Kimoko (menu **⋮** de sa fenêtre → **Désinstaller**), puis F12 → **Application** →
  **Storage** → **Clear site data**.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 27/12/2026 | task/E14.1-installable-app | | non jouée | Écrite avec la tâche (démos en pause). |
