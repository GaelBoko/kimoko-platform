# 0010 — Stack Compose de développement : écarts au pack pendant E0.2

- Statut : accepté (par Gael le 01/12/2026)
- Date : 30/11/2026
- Tâche : E0.2
- Règles concernées : INV-1, INV-3, DEP-02, DEP-05, DEP-07, DEP-11, DEP-20

## Contexte

La mise en place de la stack de développement (`infra/compose/docker-compose.yml`) a fait
apparaître six points où le pack (`DEPLOYMENT.md`, `DATABASE_DESIGN.md`) est muet, ou bien
impossible à appliquer tel qu'il est écrit :

1. **Images MinIO.** Le projet MinIO ne publie plus d'images de conteneur ni de binaires
   à jour pour l'édition communautaire. Le pack demande des images épinglées.
2. **Compte `svc-orphan-sweeper`.** `DEPLOYMENT.md` §11.1 prévoit un compte de service autorisé
   à contourner la rétention de l'archive (`s3:BypassGovernanceRetention`), utilisé par
   `storage.orphan_sweep`. Cette tâche et ses tests n'existent qu'en E3 (ADR 0006).
3. **Scripts PostgreSQL.** `DATABASE_DESIGN.md` §3 et `DEPLOYMENT.md` §9 citent
   `infra/postgres/init/01-roles.sql` et `02-databases.sql`. L'entrypoint de l'image `postgres`
   exécute tout fichier `.sql` posé dans `docker-entrypoint-initdb.d`. Il ne lit pas non plus les
   mots de passe depuis des fichiers secrets (DEP-07).
4. **MinIO derrière le proxy.** Les URL présignées sont servies sur `files.<domaine>` (DEP-02).
   Le proxy doit donc joindre MinIO. Or `DEPLOYMENT.md` §6 ne place pas `minio` sur `edge`.
5. **Sortie Internet du réseau `edge`.** `DEPLOYMENT.md` §6 indique pour `edge` « sortie via le
   proxy uniquement ». Mais avec Compose, un réseau qui publie des ports ne peut pas être
   `internal: true`. Si `edge` porte les ports, tous ses membres (keycloak, minio, puis api,
   public-api, web, portal) obtiennent une sortie Internet directe.
6. **Comptes de test Keycloak (DEP-20).** Mettre les comptes dans le fichier de realm importé
   les ferait exister partout où ce fichier est importé, production comprise.

## Décision

1. **MinIO et `mc` sont construits depuis les sources officielles**, chacun épinglé par commit
   (`infra/minio/Dockerfile`). La construction vérifie le commit obtenu, et les images de base Go
   et Debian sont épinglées par empreinte. L'image locale s'appelle
   `kimoko-minio:RELEASE.2025-10-15T17-29-55Z`. Pour monter de version, on change le commit et le
   tag dans la même PR.
2. **`svc-orphan-sweeper` est reporté à E3**, avec `storage.orphan_sweep`, ses tests et
   l'ADR 0006. D'ici là, aucun compte ne peut contourner la rétention de l'archive. `minio-init`
   le vérifie à chaque démarrage : la suppression d'un objet verrouillé par `svc-private` doit
   échouer (INV-1). Les variables `S3_ORPHAN_SWEEPER_*` restent documentées dans `.env.example`.
   Leurs secrets ne sont pas générés.
3. **Les scripts SQL sont rangés dans `infra/postgres/init/sql/`** (`01-roles.sql`,
   `02-databases.sql`). Seul `infra/postgres/init/00-init.sh` est exécuté par l'entrypoint. Il
   lit les mots de passe dans les secrets montés, les passe à `psql` en variables, puis écrit un
   `pg_hba.conf` qui limite chaque rôle à sa base. Les extensions et la configuration FTS ne
   sont pas dans ces scripts : elles relèvent de la migration E0 (E0.6, `DATABASE_DESIGN.md` §23),
   exécutée par `app_owner`.
4. **`minio` est membre de `edge`**, uniquement pour être joint par le proxy sur
   `files.<domaine>`. Caddy refuse la racine (pas de liste des buckets), et MinIO refuse tout
   accès anonyme (DEP-12).
5. **Réseau `ingress` réservé au proxy ; `edge` devient `internal: true`.** `ingress` est le seul
   réseau non interne avec `egress`, et le proxy est son seul membre : c'est lui qui publie les
   ports 80/443. Les services derrière le proxy n'ont ainsi aucune sortie directe, ce qui
   applique à la lettre « sortie via le proxy uniquement ». `egress` reste réservé à `freshclam`
   (DEP-05).
6. **Les comptes de test sont créés par le service ponctuel `keycloak-dev-users`**
   (`infra/keycloak/dev/create-dev-users.sh`). Ce script refuse de s'exécuter si
   `KIMOKO_ENVIRONMENT ≠ dev`, et `docker-compose.prod.yml` place le service dans un profil
   jamais activé. Le realm importé ne contient donc aucun compte.

Le test `backend/tests/security/test_compose_isolation.py` vérifie les points 4 à 6 ainsi que
les règles générales de la stack : seul le proxy publie des ports ; seuls `ingress` et `egress`
ne sont pas internes ; les services de développement sont absents en production.

## Options écartées

- **Images MinIO tierces ou anciennes images officielles** : chaîne d'approvisionnement non
  vérifiable, ou absence de correctifs de sécurité.
- **Remplacer MinIO par un autre stockage S3** (Garage, SeaweedFS…) : c'est un écart à une
  contrainte ✅ (« stockage S3 (MinIO) »). Il ne se décide pas pendant E0.
- **Créer `svc-orphan-sweeper` dès E0** : un compte capable de supprimer dans l'archive, sans
  code qui l'utilise ni test qui le borne, ouvre une porte inutile sur INV-1.
- **Mettre des `.sql` directement dans `docker-entrypoint-initdb.d`** : leur ordre d'exécution
  par rapport au script shell et la lecture des secrets ne sont pas maîtrisés.
- **Garder `edge` non interne** : keycloak et minio, puis l'API, auraient une sortie Internet
  directe, contrairement à `DEPLOYMENT.md` §6.
- **Comptes de test dans `realm-kimoko.json`** : ils arriveraient en production (contraire à DEP-20).

## Conséquences (code, données, migration, réversibilité)

- Le premier `make dev` construit MinIO (quelques minutes). Le `Makefile` désactive les
  attestations de construction par défaut (`BUILDX_NO_DEFAULT_ATTESTATIONS=1`) pour que
  l'empreinte de l'image reste stable et que le conteneur ne soit pas recréé à chaque fois.
- En E15, l'image MinIO sera construite par la CI et tirée par empreinte en production.
- E3 ajoutera `svc-orphan-sweeper` (politique, secrets, `minio-init`) en même temps que
  `storage.orphan_sweep`, ses tests et l'ADR 0006.
- `DEPLOYMENT.md` §6 et §9, et `DATABASE_DESIGN.md` §3, sont mis à jour dans la même PR
  (réseau `ingress`, `minio` sur `edge`, chemin `init/sql/`).
- Toutes ces décisions sont réversibles sans perte de données : elles ne touchent que la
  configuration de l'infrastructure, pas les volumes.
