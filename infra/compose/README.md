# Stack Compose de Kimoko

Ce dossier contient la stack de **développement** (`docker-compose.yml`) et la surcharge de
**staging / production** (`docker-compose.prod.yml`, squelette complété en E15).
Référence : `docs/DEPLOYMENT.md` §5 à §11, `docs/ARCHITECTURE.md` §3.

> Tout ce qui suit concerne le développement local. Les comptes, mots de passe et certificats
> décrits ici n'existent **que** dans cet environnement (DEP-20).

## Démarrer et arrêter

Toujours passer par le `Makefile`, depuis la racine du dépôt :

```bash
make dev        # crée .env et les secrets si besoin, construit MinIO, démarre et attend les services
make down       # arrête la stack (volumes conservés)
make reset-dev  # détruit volumes et secrets de dev (refusé si KIMOKO_ENVIRONMENT ≠ dev)
```

`make dev` :

1. crée `.env` à partir de `.env.example` (valeurs factices), ou le complète avec les variables
   ajoutées depuis par une nouvelle version, sans jamais modifier une valeur existante ;
2. génère les secrets locaux dans `secrets/` (ignoré par git), un fichier par secret, jamais écrasé ;
3. démarre les services longs et attend qu'ils soient sains ;
4. lance les services d'initialisation ponctuels (`minio-init`, `openbao-init`,
   `keycloak-dev-users`) et échoue si l'un d'eux échoue.

Tous les scripts d'initialisation sont idempotents : `make dev` peut être relancé à volonté.
Le premier démarrage est long : construction de MinIO depuis les sources (ADR 0010) et
téléchargement des signatures ClamAV par `freshclam` (plusieurs minutes, environ 3 Go de mémoire
pour `clamav`).

## Services

| Service | Rôle | Réseaux |
|---|---|---|
| `postgres` | Bases `kimoko_private`, `kimoko_public`, `keycloak` ; rôles `app_owner`, `app_rw`, `publisher_writer`, `public_reader`, `keycloak` (scripts `infra/postgres/init/`) | private, private-internal, public |
| `minio` | Buckets `kimoko-working`, `kimoko-archive` (Object Lock GOVERNANCE), `kimoko-derivatives`, `kimoko-public` | private, private-internal, public, edge |
| `minio-init` | Buckets, comptes de service `svc-private`, `svc-public-writer`, `svc-public-reader`, vérification de l'Object Lock | private |
| `keycloak` | Realm `kimoko` importé (`infra/keycloak/realm-kimoko.json`) | edge, private |
| `keycloak-dev-users` | Comptes de test (développement seulement) | private |
| `openbao` | Mode `-dev` (en mémoire, descellé) | private, private-internal |
| `openbao-init` | Active le moteur `transit` | private |
| `freshclam` | Mise à jour des signatures ClamAV, **seul** service avec une sortie Internet (DEP-05) | egress |
| `clamav` | `clamd`, sans sortie | private-internal |
| `api` | API privée (`kimoko api`, image `kimoko-backend` de `backend/Dockerfile`) ; santé `GET /api/v1/ready` | edge, private |
| `worker-publisher` | File `publication` (`kimoko worker --queue publication`) : **seul** processus avec les identifiants d'écriture de la zone publique (`publisher_writer`, `svc-public-writer`, INV-3) ; pas d'antivirus (ADR 0071) | private, public |
| `public-api` | API publique en lecture seule (`kimoko public-api`), aucune variable ni réseau privé (INV-3) ; santé `GET /public/v1/ready` | edge, public |
| `portal` | Portail public (Next.js, image `kimoko-portal`) : appelle `public-api` seulement, aucune variable ni réseau privé (INV-3) ; santé `GET /api/health` | edge |
| `migrate` | `kimoko migrate` : `alembic upgrade head` sur les deux bases (rôle `app_owner`). Profil `tools` : lancé par `make migrate`, jamais par `make dev` | private, public |
| `proxy` | Caddy : **seul** service qui publie des ports sur l'hôte | ingress, edge |

Les workers et `web` rejoignent la stack avec les epics qui les créent (E2.3, E4) ; `portal` l'a
rejointe avec E11.6a.
Chaque service backend reçoit exactement les variables de sa classe de configuration
(`kimoko.core.config`), ce que vérifie aussi `test_compose_isolation.py`.

Après `make dev` : `make migrate`, puis `make seed` (`kimoko seed-dev`, refusé hors `dev` ; rien
à créer avant E1). Santé, à travers le proxy :

```bash
curl -k https://app.kimoko.localhost/api/v1/health
curl -k https://portail.kimoko.localhost/public/v1/health
```

Les règles d'isolation (variables `[UNIQUEMENT x]`, zone publique, ports, images épinglées,
`cap_drop: [ALL]`, réseaux sans sortie) sont vérifiées par
`backend/tests/security/test_compose_isolation.py`.

## Domaines

Le proxy sert quatre sites sous `KIMOKO_DOMAIN` (par défaut `kimoko.localhost`) :

| Domaine | Contenu |
|---|---|
| `https://app.kimoko.localhost` | PWA privée ; API privée sous `/api` |
| `https://portail.kimoko.localhost` | Portail public ; API publique sous `/public/v1`, OAI-PMH sous `/oai` |
| `https://auth.kimoko.localhost` | Keycloak : seulement `/realms/kimoko/*` et `/resources/*` (console d'administration jamais exposée) |
| `https://files.kimoko.localhost` | MinIO, pour les URL présignées seulement (la racine renvoie 403) |
| `https://mail.kimoko.localhost` | Boîte de réception de développement (Mailpit) : e-mails envoyés par Keycloak et l'application, jamais relayés (ADR 0019) |

Les navigateurs résolvent `*.localhost` vers `127.0.0.1` sans configuration. Pour `curl`, ajouter
au besoin `--resolve app.kimoko.localhost:443:127.0.0.1`.

### Ports

Par défaut, le proxy publie 80 et 443. Si le port 80 est déjà pris (sous Windows, il est souvent
réservé par `http.sys`), choisir un autre port **sans modifier les fichiers versionnés** :

```bash
KIMOKO_PROXY_HTTP_PORT=8080 make dev
```

ou fixer `KIMOKO_PROXY_HTTP_PORT` dans votre `.env` local. Le port 80 ne sert qu'à la redirection
vers HTTPS.

## Certificats : autorité locale de Caddy

En développement, Caddy émet les certificats avec sa propre autorité locale (`local_certs`).
Tant qu'elle n'est pas approuvée, le navigateur affiche un avertissement (et `curl` exige `-k`).

Pour l'approuver sur votre poste :

```bash
docker compose -p kimoko cp proxy:/data/caddy/pki/authorities/local/root.crt ./kimoko-dev-root.crt
```

- Windows : `certutil -user -addstore Root kimoko-dev-root.crt`
- macOS : `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain kimoko-dev-root.crt`
- Linux (Debian/Ubuntu) : copier dans `/usr/local/share/ca-certificates/` puis `sudo update-ca-certificates`
- Firefox utilise son propre magasin : Paramètres › Certificats › Importer.

L'autorité est conservée dans le volume `caddy-data` ; elle change après `make reset-dev`, il faut
alors la réimporter. Ne jamais approuver ce certificat ailleurs que sur un poste de développement.

## Comptes de développement

Créés par `keycloak-dev-users` dans le realm `kimoko`, **uniquement** quand
`KIMOKO_ENVIRONMENT=dev` (DEP-20). Mot de passe commun : **`kimoko-dev-password`**.

| Compte | Rôle visé |
|---|---|
| `visitor@dev.local` | `visitor` |
| `author@dev.local` | `author` |
| `guest@dev.local` | `guest_contributor` |
| `archivist@dev.local` | `archivist` |
| `admin@dev.local` | `org_admin` |
| `supervisor@dev.local` | `central_supervisor` |
| `operator@dev.local` | `platform_operator` |

Les comptes `archivist`, `admin`, `supervisor` et `operator` sont dans le groupe `mfa-required`
(DEP-14, ADR 0015) : à la première connexion, Keycloak fait enrôler une application TOTP ; les
connexions suivantes demandent le code. Le realm est importé seulement s'il n'existe pas : après
une modification de `realm-kimoko.json`, `make reset-dev`.

Keycloak ne porte que l'identité : les rôles sont attribués par organisation dans la base de
l'application, par `make seed` (`kimoko seed-dev`), jamais lus depuis le jeton (CLAUDE.md §10.1).

Clients du realm : `kimoko-web` (public, PKCE), `kimoko-api` (audience des jetons),
`kimoko-admin` (compte de service à droits limités pour les invitations).

Le compte d'administration de Keycloak (`admin`, realm `master`) a un mot de passe aléatoire dans
`secrets/keycloak_bootstrap_admin_password` ; la console n'est pas exposée par le proxy.

## Secrets

`secrets/` contient un fichier par secret, monté en lecture seule dans `/run/secrets/` des seuls
services qui en ont besoin. Chaque service reçoit ses variables explicitement (pas d'`env_file`).
Ces fichiers sont propres à votre poste : ne jamais les committer ni les copier ailleurs.
En staging et en production, les secrets sont dans `/etc/kimoko/secrets/` (`DEPLOYMENT.md` §8).
