# 0067 — Tables privées du publisher

- Statut : proposé
- Date : 23/12/2026
- Tâche : E11.2a
- Règles concernées : INV-3, R6, R16, R17, DB-18, H-23, INV-11 ; ADR 0062, 0063, 0066

## Contexte

La ligne E11.2 de `ROADMAP.md` réunit quatre tables privées (`publication`, `publication_page`, `public_representation`, `publication_history`) et le générateur de la copie publique : page entière nettoyée, rendu partiel, texte public filtré. L'ensemble dépasse nettement la taille d'une PR (§9.6). `DATABASE_DESIGN.md` §12 donne le DDL de référence, mais le tableau des droits de `app_rw` (§3.2) accorde un `UPDATE` complet sur `publication` et `public_representation`, alors que seules leurs colonnes de fin de vie changent après l'insertion. Le trigger `trg_publication_page_number` (§15) ne vérifie que le numéro et l'état de la page source.

## Décision

1. **E11.2 est découpée en trois tâches** (validé par Gael) :
   - **E11.2a** : les quatre tables privées (cet ADR) ;
   - **E11.2b** : le domaine pur de la copie (sélection des blocs, `is_unsourced`, texte public et positions de mots filtrés, identifiant public et citation) ;
   - **E11.2c** : les fichiers de la copie (nettoyage, rendu partiel, vignette, copie légère, contrôles rejoués sur la copie).
2. **Type `app.publication_state`** (`published`, `suspended`, `withdrawn`, `expired`), créé avec les tables. Le changement d'état est fait par le service (E11.3, E12) ; aucun trigger de transition.
3. **Clés étrangères composites `(id, organization_id)`** vers toute table de l'organisation, comme en E10.1 (ADR 0057). RLS `tenant_isolation` (`ENABLE` et `FORCE`) sur les quatre tables.
4. **`trg_publication_page_number` étendu** (`BEFORE INSERT` sur `publication_page`, erreur `public_number_mismatch`). La page source doit :
   - être `archived` ;
   - appartenir au document de la publication (ajout prudent : une page d'un autre document ne peut pas entrer dans une publication) ;
   - avoir pour numéro `public_number` (R6 : la citation publique est la citation privée, H-18).
5. **`publication_history` en ajout seul** pour tous, propriétaire compris : `trg_a_append_only` et `trg_a_append_only_truncate` (fonction partagée `app.refuse_append_only()`), et aucun droit `UPDATE` ni `DELETE` pour `app_rw` (R17).
6. **Droits de `app_rw` restreints par colonne** : `SELECT` et `INSERT` sur les quatre tables ; `UPDATE` seulement sur
   - `publication` : `state`, `ended_at` ;
   - `publication_page` : `withdrawn_at` ;
   - `public_representation` : `deleted_at`.

   Aucun `DELETE` : l'historique et les empreintes restent après un retrait (H-23).
7. **Contrôles ajoutés** au DDL de référence :
   - `ck_publication_page_sha256` et `ck_public_representation_sha256` : 64 caractères hexadécimaux minuscules ;
   - `ck_public_representation_cleaning_version` : `cleaning_policy_version >= 1` ;
   - `ck_publication_download_terms` : `view_only` ou `download_allowed`, comme sur la demande.
8. **Index sur les clés étrangères** : `ix_publication_document`, `ix_publication_page_source_page`, `ix_public_representation_publication_page`, `ix_publication_history_request`, `ix_publication_history_actor`, en plus de `uq_publication_active_slug` (DB-18), `ix_publication_expiry` et `ix_publication_history` du DDL de référence.

### Écarts annoncés pour E11.2c (validés par Gael)

- **Page entière** : la copie publique réutilise le PDF/A archivé (R16), déchiffré puis nettoyé. Le nettoyage retire aussi les pièces jointes, c'est-à-dire les PDF des blocs joints au PDF/A-3b archivé. La copie publique n'est donc plus un PDF/A-3 ; les PDF des blocs seront servis à part, comme médias de bloc.
- **Outils** : nettoyage avec `pypdf` et Pillow, déjà dépendances du projet, au lieu d'exiftool, qpdf et mat2 cités par le dossier technique, qui ne sont dans aucune image.

### Point ouvert : blocs audio

`hidden_metadata.strip` répond `skipped` sur un fichier audio (ADR 0063). Seul un `uncertain` peut être levé par une personne (E10.4a). Une page qui contient un bloc audio ne peut donc pas aujourd'hui devenir publiable. **À trancher par Gael**, sans contourner INV-11 (un `skipped` n'est jamais un succès).

## Options écartées

- **Une seule PR pour E11.2** : bien au-delà de 600 lignes, et mêle migration, domaine pur et traitement de fichiers.
- **`UPDATE` complet sur `publication` et `public_representation`** (§3.2) : permettrait de changer le slug, l'empreinte ou la clé d'objet d'une copie déjà publiée.
- **Trigger limité au numéro et à l'état** : laisserait entrer une page d'un autre document de l'organisation.
- **Trigger de transition sur `publication.state`** : la machine à états reste dans le service, comme pour la demande (E10.1).

## Conséquences (code, données, migration, réversibilité)

- Code : aucun en E11.2a. Le publisher (E11.3) insère `publication`, `publication_page`, `public_representation` et `publication_history`, puis ne met à jour que les colonnes de fin de vie (E12).
- Données : aucune donnée existante.
- Migration : `e11_2a_private_publisher`, réversible ; le downgrade supprime les quatre tables, la fonction du trigger et le type.
- Tableau §3.2 de `DATABASE_DESIGN.md` mis à jour avec les droits réels.
