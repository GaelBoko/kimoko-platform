# 0096 — Registre des traitements : remplacement complet par différence

- Statut : proposé
- Date : 28/12/2026
- Tâche : E13.5a
- Règles concernées : INV-5, INV-6, SEC-01, SEC-16, API-03 ; ADR 0094, 0095 (prévus, E13.5b et E13.5c)

## Contexte

`API_SPECIFICATION.md` §8.11 prévoit `GET` et `PUT /admin/processing-register` (« remplace le registre, If-Match »). La table `app.processing_register` existe depuis E1.1 (une ligne par traitement), mais `app_rw` n'a pas `DELETE`, aucune règle ne protège les valeurs et rien n'empêche deux lignes de même nom.

## Décision

1. **Remplacement complet.** `PUT` reçoit `{"items": [...]}` et applique la différence par `name` dans une transaction : lignes absentes supprimées, lignes de même nom modifiées, nouvelles lignes ajoutées. Une ligne inchangée garde son identifiant et son `updated_at`. Un remplacement identique n'écrit rien et ne journalise rien.
2. **Version du registre.** L'ETag est le condensat de l'organisation et des couples `(id, updated_at)` de toutes les lignes : ajouter, modifier ou supprimer une ligne le change. Registre vide : ETag stable. `If-Match` est obligatoire sur `PUT` (`428`, puis `412 VERSION_CONFLICT` avec `server_version`). Un verrou consultatif par organisation sérialise les remplacements.
3. **Droits.** Permission existante `processing_register.manage` : `org_admin` seul, second facteur exigé (SEC-01) ; les autres rôles reçoivent `403`. Lecture et écriture suivent la même règle : le registre décrit des traitements, pas des contenus, mais il reste réservé à l'administration.
4. **Valeurs.** Migration : `ck_processing_register_{name,purpose,legal_basis,retention}_not_blank`, `ck_processing_register_data_categories_not_empty` (au moins une catégorie), `uq_processing_register_org_name`, `GRANT DELETE` à `app_rw`. Bornes d'API : 200 lignes, nom 200 caractères, autres textes 2 000, 30 catégories de 100. Nom en double après suppression des espaces : `422 VALIDATION_ERROR`.
5. **Journal.** `PROCESSING_REGISTER_UPDATED`, objet `processing_register`, détails `{count, added, removed, changed}` : des nombres seulement, jamais un nom, une finalité ni une catégorie (INV-6).
6. **Export.** Le JSON de `GET` fait office d'export ; pas de format dédié.
7. **Registre vide au départ.** Aucune ligne n'est créée à la création d'une organisation.

## Options écartées

- `POST`/`PATCH`/`DELETE` par ligne : plus de routes, pas de version unique du registre.
- Supprimer puis recréer toutes les lignes : perd les identifiants et `updated_by`.

## Conséquences (code, données, migration, réversibilité)

- Migration `e13_5a_private_proc_register`, réversible (contraintes et droit retirés). Des lignes existantes qui violeraient les contraintes feraient échouer la montée ; le registre est vide en pilote.
- Module `admin` : domaine (`diff`), dépôt, service, deux endpoints ; contrat OpenAPI et client régénérés.
- L'écran d'administration reste hors E13.5 (avec E13.1).
