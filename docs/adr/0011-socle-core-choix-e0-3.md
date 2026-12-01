# 0011 — Socle `core` : écarts et précisions pendant E0.3

- Statut : accepté (par Gael le 01/12/2026)
- Date : 01/12/2026
- Tâche : E0.3
- Règles concernées : DEP-07, DEP-08, H-16, INV-4, INV-5, DB-04

## Contexte

L'implémentation de `core` (configuration, base, erreurs, pagination, i18n) a rencontré cinq
points où le pack est muet ou ne colle pas tout à fait au code :

1. `ARCHITECTURE.md` §7 et `DEPLOYMENT.md` §8.1 citent quatre classes de configuration
   (`ApiSettings`, `WorkerSettings`, `PublisherSettings`, `PublicApiSettings`). Le processus
   `migrate` (`ARCHITECTURE.md` §3.3) a pourtant ses propres variables (`MIGRATION_DATABASE_*`).
2. `worker-default` et `worker-ingest` partagent `WorkerSettings`, mais pas les mêmes accès :
   SMTP et compte `orphan_sweep` pour le premier, ClamAV pour le second.
3. `ARCHITECTURE.md` §7 décrit `core.i18n` comme « catalogues gettext », alors que `CLAUDE.md`
   §9.1 parle de **clés** i18n partagées avec le client (`app.name`).
4. Pour la rotation des clés HMAC (`DEPLOYMENT.md` §8.3, « clé précédente acceptée en
   vérification »), le pack ne prévoit qu'une variable par clé.
5. L'URI `type` des erreurs (`API_SPECIFICATION.md` §4) est illustrée avec un domaine
   d'exemple (`https://kimoko.example/problems/…`).

## Décision

1. Une cinquième classe, **`MigrateSettings`**, qui ne lit que `KIMOKO_ENVIRONMENT`, le
   niveau de journal et `MIGRATION_DATABASE_*`. `PROCESS_SETTINGS` associe chaque processus à sa
   classe ; le test de `.env.example` vérifie que chaque variable `[UNIQUEMENT x]` n'est lue que
   par la classe de `x`.
2. Dans `WorkerSettings`, les variables propres à une file sont **facultatives**. La file qui en
   a besoin les exige au démarrage (`settings.require(...)`, en E0.7 puis à l'epic de la file).
   Le conteneur d'ingestion ne reçoit ainsi jamais les accès SMTP ni le compte de contournement
   de rétention.
3. **Catalogues par clés** en JSON (`core/locales/fr.json`, `en.json`), avec la même forme de
   clés que `frontend/packages/i18n`. Le français est la langue par défaut et sert de repli ;
   les deux catalogues doivent avoir les mêmes clés (test).
4. Un fichier de clé HMAC **peut contenir plusieurs lignes** : la première signe, toutes
   vérifient (`core.config.secret_lines`). La rotation n'ajoute aucune variable.
5. L'URI `type` est **relative** (`/problems/page-sealed`), ce que permet la RFC 9457 §3.1.1 :
   aucun domaine n'est inventé.

En plus, sans écart au pack :

- les secrets n'existent que sous forme `<NOM>_FILE` ; aucune variante en clair n'est déclarée,
  donc aucune ne peut être lue, quel que soit l'environnement (DEP-07) ;
- `UnitOfWork` pose le périmètre avec `set_config(…, true)`, l'équivalent paramétrable de
  `SET LOCAL`, et exige soit une organisation, soit le contexte de plateforme (INV-5, DB-04) ;
- les curseurs de pagination sont liés à l'empreinte de leur requête (endpoint, tri, filtres) et
  expirent après 24 h (`400 INVALID_CURSOR`).

## Options écartées

- Lire `MIGRATION_DATABASE_*` dans `ApiSettings` : l'API recevrait alors les identifiants du
  propriétaire des tables.
- Deux classes `DefaultWorkerSettings` et `IngestWorkerSettings` : c'est possible, mais cela
  s'écarte davantage des quatre classes du pack. À reconsidérer si les files divergent encore.
- gettext (`.po`/`.mo`) : il faut une étape de compilation, et les clés diffèrent de celles du
  client.
- Une variable `*_PREVIOUS_FILE` par clé : elle doublerait les secrets à monter.

## Conséquences

- `ARCHITECTURE.md` §7 (`core.config`, `core.i18n`) et `DEPLOYMENT.md` §8.1 sont à mettre à jour
  si cet ADR est accepté.
- `infra/compose/.env.example` est vérifié contre les cinq classes
  (`tests/unit/core/test_config.py`).
- Toutes ces décisions sont réversibles sans migration de données.
