# RCT-E14-01 — Garder l'écran et la saisie pendant une coupure

| | |
|---|---|
| Tâche | E14.1 (correctif) |
| Version minimale | `task/E14.1-keep-session-offline` |
| Durée | ~60 min (dont plusieurs attentes de 6 à 7 min) |
| Règles vérifiées | SEC-01, H-16, INV-5, ARCHITECTURE §16.2 (jetons jamais conservés dans le navigateur) |

## Objectif

Vérifier qu'une coupure de quelques minutes (réseau, service de connexion, mise en veille) ne
ferme plus l'écran et ne fait plus perdre la saisie en cours. La session est renouvelée au retour
de la connexion. Le message « Votre session a expiré. Reconnectez-vous pour continuer. »
n'apparaît que si le service de connexion **refuse** de renouveler la session.

## Ce que cette version ne couvre pas

- Au-delà de **30 minutes** sans échange avec le service de connexion, celui-ci ferme la session
  et la saisie non enregistrée est **perdue**. Garder chaque coupure sous 15 minutes.
- **Recharger la page sans réseau** est couvert par
  [RCT-E14-03](RCT-E14-03-ouvrir-l-application-sans-reseau.md). Ne pas recharger pendant une
  coupure de cette fiche : la saisie serait perdue.
- Les **brouillons hors connexion** arriveront avec E14.2 : rien n'est enregistré pendant une
  coupure.

## Prérequis

- [RCT-00](RCT-00-preparer-le-poste.md) et [RCT-E1-02](RCT-E1-02-amorcer-installation.md) jouées.
- Stack démarrée **depuis cette version** avec `make dev`, puis `make migrate` et `make seed`.
- Un navigateur avec outils de développement (F12), dans une **fenêtre de navigation privée**.
- Un terminal, pour les étapes qui arrêtent le service de connexion (Keycloak).
- Pour l'étape 14, donner à l'auteur une seconde organisation (base de développement seulement) :

```
docker exec -u postgres kimoko-database psql -d kimoko_private -c "WITH m AS (INSERT INTO app.membership (id, organization_id, user_id) SELECT gen_random_uuid(), o.id, u.id FROM app.organization o, app.app_user u WHERE o.slug = 'canari' AND u.email = 'author@dev.local' RETURNING id, organization_id) INSERT INTO app.membership_role (membership_id, organization_id, role_code) SELECT id, organization_id, 'author' FROM m"
```

Résultat attendu : `INSERT 0 1`. `INSERT 0 0` signifie que `author@dev.local` ne s'est jamais
connecté (se connecter une fois, puis relancer) ou que `make seed` n'a pas été joué.

## Données

| Valeur | |
|---|---|
| Application | `https://app.kimoko.localhost/` |
| Compte | `author@dev.local`, mot de passe `kimoko-dev-password` |
| Document | « Mouyondzi » (créé à l'étape 1) |
| Texte saisi sans enregistrer | « Saisie pendant la coupure » |

« **Préparer la saisie** » (utilisé par plusieurs étapes) : **Mes documents** → « Mouyondzi » →
**Modifier le document** → remplacer le **Titre** par « Saisie pendant la coupure », **sans**
cliquer **Enregistrer**.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Se connecter, **Mes documents**, **Nouveau document**, titre « Mouyondzi », **Créer le document** | Le document est créé et s'ouvre. | | |
| 2 | **Préparer la saisie**. Puis F12 → **Réseau** → choisir **Hors ligne** (*Offline*). Noter l'heure et attendre **6 à 7 minutes** sans rien cliquer | L'écran reste affiché avec le formulaire et « Saisie pendant la coupure ». Ni écran « Se connecter », ni message de session expirée. | | |
| 3 | Remettre le réseau (**Pas de limitation** / *No throttling*), attendre quelques secondes | La saisie est toujours là. Aucun message de session expirée. | | |
| 4 | Cliquer **Enregistrer** | « Modifications enregistrées. » Aucune reconnexion demandée. Le titre affiché est le nouveau. | | |
| 5 | Remettre le titre « Mouyondzi » et **Enregistrer**. **Préparer la saisie**, puis, dans le terminal : `docker stop kimoko-keycloak-1`. Attendre **6 à 7 minutes** sans cliquer **Enregistrer** | L'écran et la saisie restent. Aucun message de session expirée. | | |
| 6 | `docker start kimoko-keycloak-1`, attendre qu'il soit `healthy` (`docker ps`), puis encore **1 minute** ; cliquer **Enregistrer** | « Modifications enregistrées. » Aucune reconnexion demandée. | | |
| 7 | Remettre le titre « Mouyondzi » et **Enregistrer**. **Préparer la saisie**, puis mettre l'ordinateur en **veille** pendant **6 à 7 minutes** | Au réveil, l'écran et la saisie sont là, sans écran « Se connecter ». | | |
| 8 | Attendre le retour du réseau et que la stack réponde, puis **Enregistrer** | « Modifications enregistrées. » | | |
| 9 | F12 → **Application** → *Local storage* et *Session storage* de `https://app.kimoko.localhost` | Aucune valeur `access_token`, `refresh_token` ou `id_token`. Au plus `kimoko.activeOrganization.<id>` (l'état temporaire de connexion, clé `oidc.…`, disparaît une fois connecté). | | |
| 10 | **Préparer la saisie**. Fermer la session côté service de connexion (commandes sous le tableau), puis attendre **jusqu'à 6 minutes** sans rien cliquer | Écran « Se connecter » avec « Votre session a expiré. Reconnectez-vous pour continuer. » La saisie est perdue : c'est attendu dans ce cas. | | |
| 11 | Cliquer **Se connecter** et se reconnecter | Le mot de passe est redemandé, puis retour sur **le même document** (même adresse). Il porte le titre enregistré, pas la saisie perdue. | | |
| 12 | Cliquer **Se déconnecter** | Retour à l'écran « Se connecter », **sans** message de session expirée. | | |
| 13 | Sans se reconnecter : **Hors ligne** 30 secondes, rétablir le réseau, attendre **6 minutes** | Pendant la coupure, « Pas de réseau » ; au retour, « Le réseau est revenu. ». On reste déconnecté, sans message de session expirée. **Se connecter** redemande le mot de passe. | | |
| 14 | Se reconnecter. **Hors ligne** 6 à 7 minutes, rétablir, et **aussitôt** choisir « Organisation canari » dans la liste **Organisation active**, puis ouvrir **Mes documents** | Passage à l'accueil de l'organisation choisie. **Mes documents** ne montre **aucun** document de la première organisation (« Mouyondzi » absent). Revenir à la première organisation : « Mouyondzi » réapparaît. | | |
| 15 | F12 → mode appareil, largeur **375 px**. Rejouer les étapes 2 à 4 | Même comportement ; formulaire et boutons utilisables, sans défilement horizontal. | | |
| 16 | Au **clavier seul** (Tab, Maj+Tab, Entrée) : rejouer les étapes 2 à 4, en ne touchant à la souris que pour couper et rétablir le réseau | La saisie reste ; le curseur n'est pas renvoyé ailleurs pendant la coupure ; **Enregistrer** s'atteint et s'active au clavier, avec un focus visible. | | |

### Commandes de l'étape 10

La console d'administration de Keycloak n'est pas exposée : on passe par le conteneur. Dans
le terminal, exécuter la première commande, qui ouvre un shell dans le conteneur :

```
docker exec -it kimoko-keycloak-1 bash
```

Puis, dans ce shell :

```
K=/opt/keycloak/bin/kcadm.sh
$K config credentials --server http://localhost:8080 --realm master --user admin --password "$(tr -d '\r\n' < /run/secrets/keycloak_bootstrap_admin_password)" --config /tmp/kc
$K get users -r kimoko -q email=author@dev.local --fields id --config /tmp/kc
```

La dernière commande affiche un identifiant. Le mettre à la place de `IDENTIFIANT` :

```
$K create users/IDENTIFIANT/logout -r kimoko --config /tmp/kc
rm /tmp/kc
exit
```

## Remise en état

- Rétablir le réseau dans les outils du navigateur et vérifier que `kimoko-keycloak-1` tourne.
- Retirer la seconde organisation de l'auteur : depuis une base de développement, `make reset-dev`
  puis `make dev`, `make migrate`, `make bootstrap` et `make seed` (détruit les données de
  développement).
- Fermer la fenêtre privée.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 27/12/2026 | task/E14.1-keep-session-offline | | non jouée | Écrite avec la tâche (démos en pause). |
