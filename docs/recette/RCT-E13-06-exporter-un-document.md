# RCT-E13-06 — Exporter un document et suivre la fin de vie de l'export

| | |
|---|---|
| Tâche | E13.4b2 (et E13.4b1 pour la demande et le téléchargement) |
| Version minimale | `task/E13.4b2-export-expiry-revoke` |
| Durée | ~35 min |
| Règles vérifiées | INV-1, INV-4, INV-5, INV-6, INV-11, H-02, API-06, ADR 0093 |

## Objectif

Vérifier qu'un export se construit, se télécharge et se vérifie hors de la plateforme ; qu'il n'appartient qu'à son demandeur ; qu'il expire, qu'il est révoqué dès qu'une page du document est retirée, et qu'une demande sans suite ne bloque pas son demandeur.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `kimoko-worker-default` tourne.
- Ben (auteur) a un document **A** avec trois pages archivées ; la page 2 contient `canarie134b`. Il a aussi un document **B** avec une page archivée.
- Dan (`org_admin`) et Cleo (archiviste), avec un second facteur (RCT-E12-10) ; Ada, autre auteure de l'organisation.
- Python 3.9 ou plus récent sur le poste.
- Raccourcis :
  - `API=https://api.kimoko.localhost/api/v1` (`curl -k` si besoin), jeton de chaque personne et en-tête `X-Organization-Id` ;
  - `SQL_PRIV='docker exec -u postgres kimoko-database psql -d kimoko_private -c'`.
- Pour lancer la tâche quotidienne sans attendre 01:20 UTC : la forcer comme dans RCT-E12-06, étape 2, avec `archiving.expire_exports` sur la file `fixity`. Ci-dessous : « forcer la tâche ».

## Données

Fictives. Le texte `canarie134b` sert de canari.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben : `POST $API/documents/<A>/exports` avec un `Idempotency-Key` | `202`, en-tête `Location`, `state` = `requested`, `download` = `null`. | | |
| 2 | Ben : `GET $API/exports/<id>` après quelques secondes | `state` = `ready`, `expires_at` sept jours après `ready_at`, `download.url` présent. | | |
| 3 | Télécharger `download.url` dans la minute, extraire `verify_export.py` du ZIP, puis `python verify_export.py <le ZIP>` | Code de sortie `0`, aucun écart. | | |
| 4 | Réutiliser la même URL après plus de 60 secondes | `404`. | | |
| 5 | Ada, Dan et Cleo : `GET $API/exports/<id>` | `404` pour les trois. | | |
| 6 | **Révocation.** Cleo demande aussi un export de A, Ben un export de B ; attendre `ready`. Ben demande le retrait de la page 2 de A sans effacement ; Dan puis Cleo approuvent (RCT-E12-10) | Retrait `executed`. | | |
| 7 | Quelques secondes après, Ben et Cleo relisent chacun leur export de A | `state` = `revoked`, `download` = `null` pour les deux. Un lien pris juste avant le retrait répond `404`. L'export de B reste `ready`. | | |
| 8 | `$SQL_PRIV "SELECT e.state, f.purged_at IS NOT NULL FROM app.document_export e JOIN app.file_object f ON f.id = e.file_id"` | Les exports révoqués : `revoked`, `t`. Celui de B : `ready`, `f`. | | |
| 9 | Ben redemande un export de A ; attendre `ready` ; ouvrir le ZIP | Aucun fichier sous `data/pages/0002/` ; `index.json` porte la pierre tombale de la page 2 ; `canarie134b` absent. | | |
| 10 | Retirer la page 3 de A **avec** effacement (`crypto_shred` = `true`), approuvée par Dan et Cleo | L'export de l'étape 9 passe à `revoked`. | | |
| 11 | **Expiration.** Ramener la durée de vie à un jour (`$SQL_PRIV "UPDATE app.organization SET settings = settings \|\| '{\"export.ttl_days\": 1}' WHERE slug = '<slug>'"`) : elle ne vaut que pour les exports suivants. Ben redemande un export de A, attend `ready`, puis un jour | Après l'échéance, `GET` montre `expired` sans lien, avant même la tâche. | | |
| 12 | Forcer la tâche, puis reprendre la requête de l'étape 8 | `expired`, `t`. Forcer une seconde fois : rien ne change. | | |
| 13 | **Demande sans suite.** `docker stop kimoko-worker-default`, Ben demande un export de B, puis une seconde fois | `202`, puis `409 EXPORT_IN_PROGRESS`. | | |
| 14 | Supprimer la cause sans construire l'export : laisser le worker arrêté plus de `export.request_timeout_hours` (24 par défaut, 1 au minimum, paramètre d'organisation comme à l'étape 11), le redémarrer et forcer la tâche | Selon l'ordre des tâches, l'export est soit construit (`ready`), soit `failed` avec `EXPORT_TIMED_OUT`. Dans les deux cas, une nouvelle demande répond `202`. | | |
| 15 | `$SQL_PRIV "SELECT operation, actor_system, details FROM app.audit_log WHERE object_type = 'document_export' ORDER BY seq"` | `EXPORT_CREATED`, `EXPORT_REVOKED` (`document_id`, `page_id`, `withdrawal_id`), `EXPORT_EXPIRED` (`document_id`, `expires_at`), au besoin `EXPORT_FAILED`. Identifiants et dates seulement. | | |
| 16 | Chercher `canarie134b` et le titre de A dans `app.audit_log`, `app.outbox_event` et `docker logs kimoko-worker-default` | Aucune occurrence. | | |
| 17 | `make audit-verify` | Chaîne intacte. | | |

## Remise en état

Base de développement seulement : `make reset-dev` puis `make migrate seed` (un retrait est irréversible).

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 01/01/2027 | task/E13.4b2-export-expiry-revoke | | non jouée | Écrite avec la tâche (démos en pause). |
