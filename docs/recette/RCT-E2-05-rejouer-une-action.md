# RCT-E2-05 — Rejouer une action avec la même clé d'idempotence

| | |
|---|---|
| Tâche | E2.5 |
| Version minimale | `epic/E2-audit-outbox` après fusion d'E2.5a (étapes 1 à 8), d'E2.5b (étapes 9 à 14) |
| Durée | ~20 min |
| Règles vérifiées | API_SPECIFICATION §5.1 (`Idempotency-Key` : même réponse, `409 IDEMPOTENCY_KEY_REUSED`, clé mal formée `422`), DATABASE_DESIGN §13.3 et §13.6 (stockage dans la transaction de l'action, purge à 7 jours) |

## Objectif

Vérifier qu'une action renvoyée avec la même clé d'idempotence (cas d'une connexion faible : la
réponse s'est perdue, le client renvoie) ne s'exécute qu'une fois et rend la même réponse, et
qu'une clé réutilisée pour une autre requête est refusée.

> En E2.5a, l'action de démonstration est `POST /audit:verify` (clé acceptée, pas obligatoire) ;
> E2.5b ajoute l'invitation, son acceptation et l'envoi automatique de la clé par la PWA.
> Le refus `428 IDEMPOTENCY_KEY_REQUIRED` concerne les actions critiques (archiver, sceller,
> publier…), qui arrivent à partir d'E5 : il est couvert par les tests automatisés en attendant.

## Prérequis

- [RCT-E2-04](RCT-E2-04-verifier-le-journal-depuis-l-api.md), prérequis : jeton `TA`
  (`admin@dev.local` avec second facteur), variables `A` et `M`, abréviations `DC`, `SQL`, `curl-A`.
- Stack migrée en `e2_5_private_idempotency_key` et `api` reconstruite
  (`$DC --profile tools build migrate api worker-default`, `$DC --profile tools run --rm migrate`,
  `$DC up -d --wait api worker-default`).
- Une clé : `K=$(python -c "import uuid; print(uuid.uuid4())")`.
- Pour les étapes 9 à 14 : stack reconstruite après E2.5b (`$DC up -d --build --wait api web`),
  Mailpit ouvert sur https://mail.kimoko.localhost, et une variable `O` = identifiant de
  l'organisation active (`curl-A $A/me`, champ `default_organization_id`).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl-A -i -X POST -H "Idempotency-Key: $K" $A/audit:verify` | `202`, `location: /api/v1/audit/verifications/<id>` ; noter `R=<id>` | | |
| 2 | Relancer **exactement** la même commande | `202`, **même** `location` et même corps (même `id`, `"state":"pending"` : c'est la première réponse qui revient, même si le rapport est terminé depuis) | | |
| 3 | `$SQL "SELECT count(*) FROM app.audit_verification WHERE id = '$R'"` puis `$SQL "SELECT count(*) FROM app.audit_verification WHERE requested_at > now() - interval '5 minutes' AND kind = 'on_demand'"` | `1`, puis `1` : une seule vérification demandée malgré les deux envois | | |
| 4 | `curl-A -i -X POST -H "Idempotency-Key: $K" -H "Content-Type: application/json" -d '{}' $A/audit:verify` | `409`, `"code":"IDEMPOTENCY_KEY_REUSED"` : même clé, autre corps | | |
| 5 | `curl-A -i -X POST -H "Idempotency-Key: court" $A/audit:verify` | `422`, `"code":"VALIDATION_ERROR"`, champ `Idempotency-Key` | | |
| 6 | `curl-A -i -X POST $A/audit:verify` (sans clé) | `202` : la clé est acceptée ici, pas obligatoire | | |
| 7 | `$SQL "SELECT key, method_path, response_status, response_headers FROM app.idempotency_key"` (superutilisateur) | Une ligne : la clé `K`, `POST /api/v1/audit:verify`, `202`, `{"Location": "/api/v1/audit/verifications/<R>"}` ; **aucun jeton ni donnée personnelle** | | |
| 8 | Différer la purge : `$SQL "SELECT procrastinate.procrastinate_defer_jobs_v2(ARRAY[ROW('default', 'core.purge_idempotency_keys', 0, NULL, NULL, '{\"timestamp\": 0}'::jsonb, NULL, NULL)::procrastinate.procrastinate_job_to_defer_v2])"` puis, après 2 s, relancer l'étape 7 | La ligne est toujours là (moins de 7 jours) ; `docker logs kimoko-worker-default 2>&1 \| grep idempotency_keys_purged` montre `deleted=0` | | |
| 9 | `K2=$(python -c "import uuid; print(uuid.uuid4())")` puis `curl-A -i -X POST -H "Idempotency-Key: $K2" -H "Content-Type: application/json" -d '{"email":"rejeu@dev.local","roles":["author"]}' $A/organizations/$O/invitations` | `201` ; noter `I=<id>` | | |
| 10 | Relancer **exactement** la même commande | `201`, même corps (même `id`, même `expires_at`) ; Mailpit : **un seul** e-mail de première connexion pour `rejeu@dev.local` | | |
| 11 | Même clé `K2`, `"roles":["archivist"]` | `409 IDEMPOTENCY_KEY_REUSED` | | |
| 12 | `$SQL "SELECT operation FROM app.audit_log WHERE object_id = '$I'"` | Une seule ligne `USER_INVITED` | | |
| 13 | PWA : se connecter en `admin@dev.local`, *Gérer les membres*, ouvrir les outils de développement (onglet Réseau), inviter une adresse | La requête `POST …/invitations` porte un en-tête `Idempotency-Key` de la forme `xxxxxxxx-xxxx-7xxx-…` (UUIDv7) ; une seconde invitation porte une autre clé | | |
| 14 | PWA : dans l'onglet Réseau, passer en *Hors connexion*, cliquer *Inviter*, attendre quelques secondes, repasser *En ligne* (cliquer à nouveau *Inviter* si le bouton est redevenu actif, sans modifier le formulaire) | Toutes les requêtes `POST …/invitations` envoyées portent la **même** clé (TanStack Query met l'action en attente hors connexion puis la reprend avec ses variables) ; une seule invitation et un seul e-mail (étape 12 sur la nouvelle invitation : une seule entrée `USER_INVITED`) | | |

## Remise en état

Rien à faire pour les clés : elles disparaissent d'elles-mêmes à la purge du 8e jour (01:15).
Les invitations de test expirent seules (14 jours) puis sont purgées (`identity.cleanup_invitations`).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 04/12/2026 | `task/E2.5a-idempotency-key` | Claude | non jouée | Démonstrations en pause ; comportement couvert par `tests/integration/core/test_idempotency.py` et `tests/integration/admin/test_audit_verify_api.py` |
| 04/12/2026 | `task/E2.5b-idempotency-identity-pwa` | Claude | non jouée | Démonstrations en pause ; étapes 9 à 14 ajoutées, couvertes par `tests/integration/identity/test_invitations_api.py` (rejeu invitation et acceptation) et `apps/web/tests/client.test.ts` |
