# RCT-E11-09 — Moissonner en OAI-PMH

| | |
|---|---|
| Tâche | E11.5 |
| Version minimale | `main` après fusion d'E11.5 |
| Durée | ~40 min |
| Règles vérifiées | DB-26, API-17, INV-3, INV-9, ADR 0077 ; API_SPECIFICATION §11, §10.4 |

## Objectif

Vérifier que `/oai` répond en OAI-PMH 2.0 aux six verbes, en `GET` et en `POST`, avec un set par organisation et le Dublin Core de chaque publication, que le moissonnage sélectif et la reprise par `resumptionToken` fonctionnent, qu'une publication retirée, suspendue ou expirée est servie comme supprimée sans métadonnées, et qu'un validateur OAI-PMH externe accepte le dépôt.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; `public-api` et `worker-publisher` tournent ; `KIMOKO_OAI_ADMIN_EMAIL` renseignée.
- Deux organisations ayant chacune au moins une publication `published` (RCT-E11-04) ; une publication retirée ; le mot `canarie11e` dans le titre d'une publication ensuite suspendue (`UPDATE pub.publication SET is_active = false, updated_at = now()` en dev) ; `publisher rebuild --org <slug>` lancé une fois pour compléter le Dublin Core des publications antérieures.
- Raccourci : `OAI=https://portail.kimoko.localhost/oai` (ajouter `-k` à `curl` si besoin).

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `curl -sk "$OAI?verb=Identify"` | `200`, `text/xml` ; `repositoryName`, `baseURL` = `…/oai`, `protocolVersion` 2.0, `adminEmail`, `earliestDatestamp`, `deletedRecord` = `persistent`, `granularity` = `YYYY-MM-DDThh:mm:ssZ`. | | |
| 2 | `?verb=ListMetadataFormats` | `oai_dc` seulement, avec son schéma et son espace de noms. | | |
| 3 | `?verb=ListSets` | Un set par organisation (`setSpec` = slug, `setName` = nom). | | |
| 4 | `?verb=ListRecords&metadataPrefix=oai_dc` | Un enregistrement par publication, triés par identifiant `oai:<domaine>:<org>/<slug>` ; Dublin Core : `title`, `description`, `publisher`, `type`, `subject`, `identifier` (×2, dont l'URL du portail), `date`, `language`, `format`, `rights` ; jamais de `creator`. | | |
| 5 | `?verb=GetRecord&identifier=<publication retirée>&metadataPrefix=oai_dc` | En-tête `status="deleted"`, date du retrait, pas de `<metadata>`. | | |
| 6 | Même chose pour la publication suspendue, puis pour une publication dont `expires_at` est passé | Supprimée dès la requête ; date = suspension ou expiration. | | |
| 7 | `?verb=ListIdentifiers&metadataPrefix=oai_dc&set=<org>` ; `&from=AAAA-MM-JJ` ; `&until=AAAA-MM-JJThh:mm:ssZ` | Seuls les enregistrements du set ou de l'intervalle (bornes incluses). `from` et `until` de granularités différentes : `badArgument`. | | |
| 8 | Plus de 100 publications (ou base de test) : suivre `resumptionToken` jusqu'à la fin | Chaque enregistrement une seule fois ; la dernière page porte un `<resumptionToken/>` vide. Jeton altéré, ou repris avec un autre verbe : `badResumptionToken`. | | |
| 9 | `curl -sk -X POST -d "verb=ListIdentifiers&metadataPrefix=oai_dc" "$OAI"` | Même réponse qu'en `GET`. | | |
| 10 | `?verb=Rien`, sans `verb`, `verb=Identify&verb=Identify`, `metadataPrefix=marc21`, identifiant inconnu, set inconnu | `200` avec `<error>` : `badVerb`, `badVerb`, `badArgument`, `cannotDisseminateFormat`, `idDoesNotExist`, `noRecordsMatch` ; `<request>` sans attribut sur `badVerb` et `badArgument`. | | |
| 11 | Plus de 30 requêtes en une minute depuis la même adresse | `429 RATE_LIMITED` ; `/public/v1` reste servi. | | |
| 12 | Validateur OAI-PMH externe (instance joignable depuis Internet, staging) sur `…/oai` | Aucun échec. | | |
| 13 | Chercher `canarie11e` dans toutes les réponses et dans `docker logs kimoko-public-api` | Aucune occurrence (INV-9). | | |

## Remise en état

Base de développement seulement : annuler les `UPDATE` de dev, ou `make reset-dev` puis `make migrate seed`.

## Historique

| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
| 26/12/2026 | task/E11.5-oai-pmh | | non jouée | Écrite avec la tâche (démos en pause). |
