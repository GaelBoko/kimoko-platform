# 0077 — OAI-PMH : statut lu avec la publication, Dublin Core sans donnée personnelle

- Statut : proposé
- Date : 26/12/2026
- Tâche : E11.5
- Règles concernées : API_SPECIFICATION §11, §10.4 ; DB-26 ; API-17 ; INV-3, INV-9 ; ADR 0066, 0072, 0074

## Contexte

`API_SPECIFICATION.md` §11 fixe le protocole (OAI-PMH 2.0, `oai_dc`, un set par organisation, une publication par enregistrement, suppressions persistantes, `resumptionToken` de 100 enregistrements, source unique `pub.oai_record`). Quatre points restent ouverts :

- **Fins de publication.** Le publisher ne marque `pub.oai_record.is_deleted` qu'au **retrait** (ADR 0066). Une publication **suspendue** (seul `is_active` passe à faux) ou **expirée** (avant la tâche quotidienne d'E12.1) exposerait encore ses métadonnées aux moissonneurs, alors que l'API publique répond `404` (API-17).
- **Dublin Core.** Le publisher n'écrit qu'un Dublin Core minimal (ADR 0072, décision 9 : « le format complet vient avec E11.5 »).
- **`Identify`** exige un nom de dépôt et une adresse de contact (`adminEmail`) qu'aucune variable ne porte.
- **Méthodes.** Le protocole impose `GET` et `POST` ; le CORS public n'autorise que `GET`.

## Décision

1. **Statut lu avec la publication.** À la lecture, `pub.oai_record` est joint à `pub.publication` : un enregistrement dont la publication est inactive, expirée à l'heure de la requête ou absente est servi comme **supprimé** (en-tête `status="deleted"`, sans métadonnées). Sa date est la plus récente de celle de l'enregistrement, de l'expiration passée et de `pub.publication.updated_at` (suspension), pour qu'un moissonnage incrémental voie le changement. `metadata_dc` reste la seule source des métadonnées. E12.1 écrira ces fins dans `pub.oai_record` ; la lecture restera correcte.
2. **Dublin Core complété par le publisher** : `title`, `description`, `publisher` (l'organisation), `type` (type de document), `subject` (catégorie), `identifier` (identifiant public `{org}/{slug}` et URL `{KIMOKO_PUBLIC_URL}/p/{org}/{slug}`), `date` (publication), `language`, `format` (`text/html`), `rights` (licence). **Pas de `creator`** : aucune donnée personnelle ne sort (l'organisation est l'éditeur). Les éléments inconnus sont omis. Les enregistrements existants sont complétés à la prochaine publication ou par `publisher rebuild`. Les dates du document (`coverage`) ne sont pas disponibles dans la copie publique en phase 1.
3. **`Identify`** : deux réglages de `public-api`, `KIMOKO_OAI_REPOSITORY_NAME` (`Kimoko` par défaut) et `KIMOKO_OAI_ADMIN_EMAIL` (obligatoire) ; `baseURL` = `KIMOKO_PUBLIC_URL` + `/oai` ; `earliestDatestamp` = plus ancienne date d'enregistrement (borne inférieure de toutes les dates servies).
4. **`GET` et `POST`** (formulaire, 8 Kio au plus) ; le CORS reste limité à `GET`. Débit `oai` : 30 requêtes par minute et par adresse, `POST` compris.
5. **Protocole.** XML produit par la bibliothèque standard (valeurs échappées, caractères interdits en XML retirés) ; seuls les quinze éléments Dublin Core sont servis. Erreurs du protocole avec un statut `200`. Listes triées par identifiant ; `resumptionToken` signé (même signature que les curseurs), qui reprend le verbe et la sélection d'origine ; dernière page d'une liste reprise avec un jeton vide ; pas de `completeListSize` (aucun compteur public). `from` et `until` au jour ou à la seconde, `until` inclus jusqu'à la fin de l'unité donnée. Route hors du contrat OpenAPI.
6. **`FORWARDED_ALLOW_IPS`** (ADR 0074) devient un réglage de `public-api` transmis à uvicorn par `kimoko public-api` : le test de moindre privilège du compose (`test_compose_isolation.py`) exige que chaque variable d'un service soit un de ses réglages, et échouait depuis E11.4a.

## Options écartées

- **Servir les métadonnées tant que `is_deleted` est faux** : une publication suspendue ou expirée resterait moissonnable (API-17).
- **Masquer les enregistrements des publications suspendues** : un moissonneur qui les a déjà reçus ne saurait jamais qu'ils ont disparu.
- **Construire le Dublin Core à la lecture depuis `pub.publication`** : contredit « source unique `pub.oai_record` » et perd les enregistrements supprimés dont la publication a été effacée.
- **Ajouter `creator`** (nom de l'auteur) : donnée personnelle, hors de ce que la zone publique peut contenir.
- **Valider contre les schémas XSD dans les tests** : exige de télécharger les schémas ; la structure est vérifiée par les tests et le validateur externe est une étape de la recette.

## Conséquences (code, données, migration, réversibilité)

- **Code** : `public_api/oai_protocol.py`, `repositories/oai.py`, `routers/oai.py`, `main_public_api.py` ; `publisher/assembly.py`, `service.py`, `rebuild.py`, `handlers.py` (URL du portail) ; `core/config.py`, `cli.py`.
- **Configuration** : `KIMOKO_OAI_REPOSITORY_NAME`, `KIMOKO_OAI_ADMIN_EMAIL`, `FORWARDED_ALLOW_IPS` dans `.env.example`, le compose et `DEPLOYMENT.md`.
- **Données** : aucune migration.
- **Réversibilité** : simple ; quand E12.1 écrira les fins dans `pub.oai_record`, la lecture jointe restera juste.
