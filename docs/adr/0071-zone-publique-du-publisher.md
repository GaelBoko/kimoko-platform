# 0071 — Zone publique du publisher : clés, écritures, purge du cache et démarrage

- Statut : proposé
- Date : 23/12/2026
- Tâche : E11.3a
- Règles concernées : INV-3, INV-9, H-23, DEP-09, DEP-12 ; ADR 0003, 0066, 0070

## Contexte

E11.3 livre le publisher, seule passerelle vers la zone publique (ADR 0003). E11.3a pose les briques qui écrivent dans `kimoko_public` et dans le bucket `public`. Elles seront appelées par la publication d'une demande `ready` (E11.3b) et par `kimoko publisher rebuild` (E11.3c). Cette tâche a fait apparaître quatre points que le pack ne tranche pas :

- **Clé des objets publics.** ARCHITECTURE §13.2 donne la clé privée, qui contient `document_id` et `page_id`. Or DATABASE_DESIGN §16 interdit d'exposer un identifiant de page privée.
- **Purge du cache.** DEP-09 prévoit un point de purge du cache, mais le proxy Caddy n'a aujourd'hui aucun cache. C'est une divergence entre DEPLOYMENT §10 et l'infrastructure réelle.
- **Antivirus.** `PublisherSettings` exigeait les variables `CLAMAV_*`, alors que `clamav` n'est joignable que sur le réseau `private-internal`. DEPLOYMENT §6 ne place pas `worker-publisher` sur ce réseau.
- **Colonne `block_id`.** La colonne `public_representation.block_id`, validée à l'ADR 0070, restait à créer.

## Décision

1. **Clé du bucket `public`** : `{organization_id}/{publication_id}/{publication_page_id}/{kind}/{sha256}.{ext}` (`publisher/keys.py`).
   - La clé ne contient que des identifiants de la zone publique, jamais celui d'une page ou d'un bloc privé.
   - Les objets sont adressés par leur contenu, à la manière d'ARCHITECTURE §13.2 : une clé correspond à une empreinte.
   - L'extension découle du type du fichier (`pdf`, `webp`, `txt`, `json`). Un fichier d'un autre type n'est jamais envoyé.
2. **Client S3 propre au publisher** (`publisher/bucket.py`), et non l'`ObjectStore` de `storage`.
   - Les identifiants d'écriture du bucket `public` ne sortent ainsi jamais du paquet `publication/publisher/` (règle `publisher-only` de `check_module_boundaries.py`).
   - L'écriture utilise `IfNoneMatch: *` : un objet déjà présent porte la même empreinte, donc le même contenu. Il n'est pas réécrit, et le rejeu d'une tâche n'écrit rien deux fois.
   - La suppression est idempotente.
   - Aucune politique anonyme n'est ajoutée sur le bucket (DEP-12).
3. **Écritures dans `pub`** (`publisher/repositories/public_zone.py`). Toutes les requêtes sont paramétrées, et l'heure est fixée par l'appelant (`core.clock`).
   - **`write_publication`** remplace exactement l'état public d'une publication, dans la transaction de l'appelant (une transaction par publication) :
     - organisation, publication, pages, recherche et notice OAI par `INSERT … ON CONFLICT … DO UPDATE` ;
     - les pages absentes du nouveau contenu sont supprimées, enfants d'abord (entrée de recherche, blocs, page), car il n'y a pas de cascade (ADR 0066) ;
     - les blocs d'une page sont supprimés puis réécrits avec de nouveaux UUIDv7 (`core.ids`), jamais l'identifiant d'un bloc privé ;
     - `title_cache` reprend le titre de la page ou, à défaut, celui de la publication.
   - **`withdraw_publication`** applique la règle H-23 de DATABASE_DESIGN §16 : entrées de recherche, blocs et pages supprimés ; publication inactive avec zéro page ; notice OAI marquée supprimée. Elle est idempotente et prête pour E11.3c et E12.
   - **`active_publication_ids`** liste les publications actives d'une organisation, pour la reconstruction (E11.3c).
4. **Purge du cache (DEP-09)** : interface `CachePurger` (`publisher/cache.py`).
   - **Avec un point de purge** : `HttpCachePurger` envoie un `POST` sur `PUBLIC_CACHE_PURGE_URL` avec l'en-tête `Surrogate-Key: pub-<publication_id>` (la clé que `public-api` annonce, API_SPECIFICATION §2), avec un délai de 5 s.
   - **Sans cette variable facultative** : `NullCachePurger` écrit seulement `public_cache_purge_skipped` dans le journal technique.
   - **Échec** : une erreur réseau ou une réponse en échec est notée `public_cache_purge_failed` et ne fait pas échouer la publication. Le cache expire de lui-même (`s-maxage=300`).
5. **Contrôle au démarrage** : `worker-publisher` ouvre la zone publique (`publisher/zone.py`) avant de prendre une tâche. Il vérifie qu'il est connecté en `publisher_writer` à `kimoko_public` et qu'il atteint le bucket. Sinon, le worker s'arrête (ARCHITECTURE §3.3) au lieu de prendre des tâches qu'il ne pourrait pas finir. Une variable manquante est déjà refusée au chargement de `PublisherSettings`.
6. **Pas d'antivirus dans `worker-publisher`** : la copie publique est faite de fichiers déjà analysés au téléversement (`scan_state`, E3.4). Elle ne rejoue que `security.formats` et `hidden_metadata.strip` (ADR 0069). `PublisherSettings` n'exige donc plus `CLAMAV_HOST` ni `CLAMAV_PORT`, et le service n'a ni ces variables ni de dépendance à `clamav`. Ses réseaux sont `private` et `public`, conformes à DEPLOYMENT §6.
7. **Colonne `public_representation.block_id`**, validée à l'ADR 0070 (migration `e11_3a_private_repr_block`) :
   - `uuid` facultatif, clé étrangère composite `fk_public_representation_block` `(block_id, organization_id)` vers `block`, index partiel `ix_public_representation_block` ;
   - NULL pour les fichiers de la page entière ;
   - aucun droit nouveau : `app_rw` insère déjà des lignes entières (ADR 0067).

## Options écartées

- **La clé privée d'ARCHITECTURE §13.2 dans le bucket public** : elle exposerait les identifiants de document et de page privés.
- **Réutiliser l'`ObjectStore` de `storage`** : les identifiants publics en écriture passeraient par un module que d'autres processus importent.
- **Mettre à jour les blocs ligne à ligne** : il faudrait un identifiant stable par bloc public, ou réutiliser l'identifiant privé. Réécrire les blocs d'une page dans la même transaction donne le même résultat sans cela.
- **Faire échouer la publication quand la purge échoue** : un cache indisponible retarderait la mise en ligne sans protéger quoi que ce soit, puisque le cache expire de lui-même.
- **Ajouter un cache au proxy dès maintenant** : il faudrait un module Caddy ou un service de plus, donc un ADR d'infrastructure. Ce n'est pas dans le périmètre d'E11.3.
- **Faire rejoindre `private-internal` à `worker-publisher` pour atteindre `clamav`** : un réseau et des variables de plus pour un contrôle que la copie ne rejoue pas, et un écart à DEPLOYMENT §6.

## Conséquences (code, données, migration, réversibilité)

- **Code** :
  - paquet `publication/publisher/` : `keys`, `bucket`, `cache`, `rows`, `zone`, `repositories/public_zone` ;
  - `worker.py` : ouverture et contrôle de la zone pour la file `publication` ;
  - `PublisherSettings` : ajout de `public_cache_purge_url`, retrait des variables de l'antivirus.
- **Infrastructure** : service `worker-publisher` dans `docker-compose.yml` (réseaux `private` et `public`, sans antivirus), variable `PUBLIC_CACHE_PURGE_URL` dans `.env.example`.
- **Données** : aucune écriture tant qu'E11.3b n'appelle pas ces briques.
- **Migration** : une migration privée réversible (le downgrade retire l'index, la contrainte et la colonne).
- **Réversibilité** : simple. Le format des clés publiques n'engage que le bucket `public`, qui est reconstructible (`publisher rebuild`).
