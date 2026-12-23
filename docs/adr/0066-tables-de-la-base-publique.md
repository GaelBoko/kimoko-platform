# 0066 — Tables de la base publique

- Statut : proposé
- Date : 23/12/2026
- Tâche : E11.1
- Règles concernées : INV-3, INV-9, DB-18, DB-26, H-23 ; ADR 0003

## Contexte

La migration E0.6 a créé le schéma `pub`, la configuration `pub.french_unaccent` et les droits par défaut (`SELECT` pour `public_reader`, écriture pour `publisher_writer`). Aucune table n'existait encore. `DATABASE_DESIGN.md` §16 donne le DDL de la base publique, mais sans nommer ses contraintes ni prévoir les suppressions par publication du retrait (H-23). Il plaçait aussi `pub.incoming_report` avec les autres tables, alors que §23 la rattache à E12.

## Décision

1. **Tables de §16 sans `pub.incoming_report`.** La migration `e11_1_public_tables` crée `pub.organization`, `pub.publication`, `pub.page`, `pub.block`, `pub.search_entry` et `pub.oai_record`. `pub.incoming_report`, avec son droit d'écriture seule pour `public_reader` (ARCH-07), arrive en E12 avec le signalement.
2. **Pas de RLS sur `pub`.** Tout ce qui y figure est public et reconstructible depuis la base privée (`kimoko publisher rebuild`). `public_reader` ne fait que lire ; seul `publisher_writer` écrit (INV-3). L'isolation qui protège les fonds privés reste physique : bases, rôles et bucket séparés (ADR 0003, INV-9).
3. **Contraintes nommées** selon §9.4 : `uq_pub_organization_slug`, `fk_pub_<table>_<colonne>`, `uq_pub_page_number`, `uq_pub_block_position`, `uq_pub_publication_active_slug` (DB-18).
4. **Contrôles ajoutés** :
   - `ck_pub_page_number` : `number > 0` ;
   - `ck_pub_page_sha256` : `public_sha256` en 64 caractères hexadécimaux minuscules (NULL permis) ;
   - `ck_pub_publication_page_count` : `public_page_count >= 0` ;
   - `ck_pub_oai_record_deleted` : `is_deleted = (metadata_dc IS NULL)`. Un enregistrement supprimé n'a plus de métadonnées, un enregistrement vivant en a toujours (DB-26).
5. **Pas de `CHECK` sur les valeurs d'enum** (`type`, `status`, `origin`, `validation_level`, `date_precision`) : la base publique n'a pas à suivre l'évolution des enums privés. Le publisher n'écrit que des valeurs issues de ces enums.
6. **Index `ix_pub_search_entry_publication_id`** : le retrait et l'expiration (H-23) suppriment les entrées de recherche d'une publication. Les suppressions de `pub.page` et `pub.block` sont déjà servies par `uq_pub_page_number` et `uq_pub_block_position`.
7. **Clés étrangères sans `ON DELETE CASCADE`** : le publisher supprime les enfants avant les parents, dans une transaction (E11.3). Une suppression oubliée échoue au lieu d'emporter des lignes en silence. `pub.oai_record` n'a pas de clé étrangère : un enregistrement supprimé survit à sa publication (DB-26).
8. **`updated_at DEFAULT now()` est conservé.** La base publique n'a pas de `touch_updated_at` : le publisher fixera la valeur lui-même avec `core.clock` (E11.3).

## Options écartées

- **RLS par organisation sur `pub`** : sans objet pour des données publiques lues par un seul rôle en lecture seule. Elle ajouterait un contexte (`app.current_org_id`) que la recherche multi-organisations devrait contourner.
- **`CHECK` d'enum** ou types `ENUM` copiés : ils doublent les enums privés et imposent une migration publique à chaque nouvelle valeur.
- **`ON DELETE CASCADE`** : plus court pour le publisher, mais masque une suppression mal ordonnée.
- **Créer `pub.incoming_report` dès E11.1** : son droit particulier et son relevé appartiennent au signalement (E12).

## Conséquences (code, données, migration, réversibilité)

- Code : aucun en E11.1. Le publisher (E11.3) écrit par `INSERT … ON CONFLICT (id) DO UPDATE` et fixe `updated_at` ; l'API publique (E11.4) lit ces tables.
- Données : aucune donnée existante ; la base publique reste reconstructible.
- Migration : réversible. Le downgrade supprime les six tables dans l'ordre inverse, puis le `DROP SCHEMA pub` (RESTRICT) d'E0.6 vérifie qu'il ne reste aucun objet.
