# RCT-E4-30 — Préparer les comptes et lancer les parcours P1 et P2 (clôture d'E4)

| | |
|---|---|
| Tâche | E4 (critère d'acceptation) |
| Version minimale | `epic/E4-documents`, f2abd93 ; images reconstruites et base migrée |
| Durée | ~15 min |
| Règles vérifiées | Parcours P1 et P2, R1, H-08, H-36 |

## Objectif

Préparer un auteur et un invité sur la pile de développement, puis exécuter les tests de bout en bout P1 et P2, dernier critère bloquant pour clore E4.

## Prérequis

La pile doit tourner. Si la machine a redémarré, dans **PowerShell**, à la racine du dépôt :

```powershell
$env:KIMOKO_PROXY_HTTP_PORT = "8880"   # le port 80 est occupé par Windows
docker compose --project-directory infra/compose -f infra/compose/docker-compose.yml up -d
docker ps --filter name=kimoko        # attendre « healthy »
```

Accepter le certificat local (« Paramètres avancés » puis « Continuer ») sur chacune de ces adresses :

- https://app.kimoko.localhost (application, en `https`) ;
- https://auth.kimoko.localhost/realms/kimoko/.well-known/openid-configuration (connexion ; sans cela, « Se connecter » peut rester sans effet) ;
- https://mail.kimoko.localhost (boîte de test) ;
- https://files.kimoko.localhost (fichiers ; une erreur « Access Denied » y est normale).

## Données

| Compte | Mot de passe | Second facteur |
|---|---|---|
| `admin@dev.local` | `kimoko-dev-password` | oui : code à 6 chiffres de l'application d'authentification du téléphone |
| `author@dev.local` | `kimoko-dev-password` | non |
| `guest@dev.local` | `kimoko-dev-password` | non |

Aucun e-mail ne part sur Internet en développement : tout arrive dans https://mail.kimoko.localhost.

## Où l'on en est (08/12/2026)

Reportée : le développement continue d'abord.

- Fait : pile reconstruite et base migrée ; connexion de `admin@dev.local` avec son code.
- **À faire** : `author@dev.local` n'a que « Visiteur » ; `guest@dev.local` n'est ni invité ni membre ; les parcours n'ont pas été lancés.
- Une invitation d'essai vers une adresse personnelle est en attente ; elle ne sert pas aux parcours, qui utilisent uniquement les comptes `@dev.local`.
- Si la branche a avancé depuis, reconstruire les images et migrer la base (`make dev` puis `make migrate`) avant de commencer.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Se connecter avec `admin@dev.local`, puis « Gérer les membres » | La liste des membres s'affiche. | | |
| 2 | Dans la liste des membres, **sous le formulaire d'invitation**, sur la ligne `author@dev.local`, cocher « Auteur » en gardant « Visiteur », puis « Enregistrer les rôles » | « Rôles enregistrés. » | | |
| 3 | « Inviter une personne » : `guest@dev.local`, rôle « Visiteur » seulement, « Envoyer l'invitation » | « Invitation enregistrée pour guest@dev.local… » (si « déjà membre », passer à l'étape 5). | | |
| 4 | Dans une **fenêtre privée**, se connecter avec `guest@dev.local`, puis « Accepter l'invitation de … » | L'invitation disparaît ; l'organisation est accessible. | | |
| 5 | PowerShell : `cd frontend` puis `corepack pnpm --filter @kimoko/e2e e2e` | P1 et P2 réussis, en largeur bureau et mobile (4 tests). | | |

Si l'étape 5 signale un navigateur absent : `$env:E2E_CHANNEL = "chrome"`, puis relancer.

L'étape 5 peut être confiée à Claude Code (« comptes prêts »), qui note le résultat dans le [rapport d'E4](../rapports/E4-rapport-fin-epic.md).

## En cas de problème

| Ce que l'on voit | Cause | Que faire |
|---|---|---|
| « Se connecter » a un contour gris | Style normal du bouton, il n'est pas désactivé | Cliquer |
| « Se connecter » reste sans effet | Certificat de `auth.kimoko.localhost` non accepté | Ouvrir l'adresse de connexion des prérequis, accepter, recharger |
| « Code à usage unique » demandé | Second facteur déjà enregistré pour `admin@dev.local` | Saisir les 6 chiffres de l'entrée « Kimoko » de l'application d'authentification du téléphone |
| « Le code d'authentification est invalide » | Mauvaise entrée, code expiré, ou second facteur d'un autre téléphone | Essayer le code suivant ; vérifier l'heure automatique ; sinon faire réinitialiser le second facteur (un QR code réapparaît) |
| Aucun e-mail reçu | En développement, rien ne part sur Internet | Lire https://mail.kimoko.localhost |
| Invitation ou rôles refusés (`403`) | Session sans le droit requis, probablement sans second facteur | Se déconnecter, se reconnecter avec `admin@dev.local` et son code |
| Erreur « port 80 » au démarrage | Port réservé par Windows | Définir `KIMOKO_PROXY_HTTP_PORT` à `8880` (prérequis) |
| Construction de l'image `web` en échec sur « Could not download the pnpm binary » | Réseau | Relancer la construction |

## Remise en état

Les parcours laissent des documents fictifs. `make reset-dev` (destructif : efface toute la base de développement) seulement si l'on veut repartir de zéro.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 08/12/2026 | f2abd93 | Gael | à reprendre | Connexion de `admin@dev.local` réussie ; étapes 2 à 5 à faire |
| 08/12/2026 | f2abd93 | Gael | reportée | Rôles et invitation de `guest@dev.local` non enregistrés ; reprise plus tard |
