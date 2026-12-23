# RCT-E11-01 — Tables de la base publique et droits des rôles

| | |
|---|---|
| Tâche | E11.1 |
| Version minimale | `main` après fusion d'E11.1 |
| Durée | ~10 min |
| Règles vérifiées | INV-3, DB-18, DB-26, ADR 0003, ADR 0066 |

## Objectif

Vérifier que la base `kimoko_public` contient les tables de la copie publique, que `public_reader` ne peut que lire, que `publisher_writer` peut écrire, et qu'un slug redevient libre une fois la publication inactive.

## Prérequis

- Stack démarrée : `make dev`, puis `make migrate`.
- Variable de commodité (Git Bash) :
  `PUB="docker exec -u postgres kimoko-database psql -d kimoko_public -v ON_ERROR_STOP=0 -c"`.
- Toutes les données saisies sont fictives et supprimées en fin de fiche.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | `$PUB "SELECT version_num FROM public.alembic_version"` | `e11_1_public_tables`. | | |
| 2 | `$PUB "\dt pub.*"` | Six tables : `block`, `oai_record`, `organization`, `page`, `publication`, `search_entry`. Pas de `incoming_report` (E12). | | |
| 3 | `$PUB "SET ROLE public_reader; SELECT count(*) FROM pub.publication"` | `0`, sans erreur. | | |
| 4 | `$PUB "SET ROLE public_reader; INSERT INTO pub.organization VALUES (gen_random_uuid(), 'essai', 'Essai')"` | `ERROR: permission denied for table organization`. | | |
| 5 | `$PUB "SET ROLE public_reader; CREATE TABLE pub.x (id int)"` | `ERROR: permission denied for schema pub`. | | |
| 6 | `$PUB "SET ROLE publisher_writer; INSERT INTO pub.organization VALUES ('01900000-0000-7000-8000-000000000001', 'essai', 'Essai')"` | `INSERT 0 1`. | | |
| 7 | `$PUB "SET ROLE publisher_writer; INSERT INTO pub.publication (id, organization_id, slug, title, published_at, download_terms, public_page_count) VALUES ('01900000-0000-7000-8000-000000000002', '01900000-0000-7000-8000-000000000001', 'carnet', 'Carnet', now(), 'none', 0)"` | `INSERT 0 1`. | | |
| 8 | Rejouer l'étape 7 avec l'identifiant `…0003` et le même slug `carnet` | `ERROR: duplicate key value violates unique constraint "uq_pub_publication_active_slug"`. | | |
| 9 | `$PUB "SET ROLE publisher_writer; UPDATE pub.publication SET is_active = false WHERE slug = 'carnet'"`, puis rejouer l'étape 8 | `UPDATE 1`, puis `INSERT 0 1` : le slug est réutilisable après retrait (DB-18). | | |
| 10 | `$PUB "SET ROLE publisher_writer; INSERT INTO pub.oai_record (identifier, publication_id, set_spec, datestamp, is_deleted) VALUES ('oai:essai:essai/carnet', '01900000-0000-7000-8000-000000000002', 'essai', now(), false)"` | `ERROR: … violates check constraint "ck_pub_oai_record_deleted"` (un enregistrement vivant a des métadonnées). | | |
| 11 | `$PUB "SET ROLE publisher_writer; DELETE FROM pub.organization"` | `ERROR: … violates foreign key constraint "fk_pub_publication_organization_id"` : pas de suppression en cascade. | | |
| 12 | `$PUB "SET ROLE publisher_writer; CREATE TABLE pub.x (id int)"` | `ERROR: permission denied for schema pub`. | | |

## Remise en état

```
$PUB "SET ROLE publisher_writer; DELETE FROM pub.publication; DELETE FROM pub.organization"
make down
```

## Historique

| Date | Version | Résultat | Observations |
|---|---|---|---|
| 23/12/2026 | task/E11.1-public-schema | non jouée | Écrite avec la tâche. |
