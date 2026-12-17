# 0047 — Import : l'état `accepting` et un seul import actif par document

- Statut : proposé
- Date : 17/12/2026
- Tâche : E7.1
- Règles concernées : R10 à R13, DOM-10, INV-1, INV-5, INV-10 ; API-15 ; `DATABASE_DESIGN.md` §11, `DOMAIN_MODEL.md` §6.3

## Contexte

E7.1 crée `imported_file` et `import_page_preview`. Deux points du DDL de référence se contredisent avec d'autres règles du pack. Gael a validé le 17/12/2026 les deux corrections proposées.

1. **`UNIQUE (document_id)` contre R13.** Le DDL n'admet qu'un import par document. Or R13 (décision ✅) et `POST /imports {file_id, document_id}` (`API_SPECIFICATION.md` §9) prévoient qu'un document importé non scellé reçoive d'autres fichiers à la fin, donc plusieurs imports successifs sur le même document.
2. **Pas d'état pour l'acceptation asynchrone.** `POST /imports/{id}/accept` répond `202` et archive les pages une par une, chacune dans sa transaction ; une panne en cours de route met l'import en `failed` et laisse archivées les pages déjà traitées (API-15, INV-1). Le diagramme de `DOMAIN_MODEL.md` §6.3 passe pourtant directement de `awaiting_review` à `accepted`, et `ck_imported_file_accepted` exige `accepted_at` : aucun état ne décrit « acceptation en cours ».

## Décision

1. **Un import *actif* par document**, pas un seul import. `UNIQUE (document_id)` est remplacé par l'index unique partiel `uq_imported_file_active_document` sur `document_id` pour les états `uploaded`, `scanning`, `converting`, `awaiting_review`, `accepting`. Les imports terminés s'accumulent. Le plus prudent : deux fichiers ne s'ajoutent jamais en même temps au même document.
2. **Nouvel état `accepting`** : `awaiting_review → accepting → accepted | failed`. Il est ajouté au type `import_state` **dès sa création** (le type n'existait pas), donc sans `ALTER TYPE` ni retour arrière impossible. `accepted_at` et `accepted_by` ne sont posés qu'à la fin. `archived_pages / page_count` (API-15) se calcule avec `import_page_preview.created_page_id`.
3. **Gardes en base, doublées par le domaine.** La table de transitions vit en données dans `kimoko.modules.archiving.domain.imports` et dans le trigger `trg_a_imported_file_transition` ; un test d'intégration compare les 64 couples d'états. `failed`, `accepted` et `rejected` sont terminaux : la ligne est figée. Le reste des gardes est dans la migration `e7_1_private_import`.
4. **Compléments aux contraintes du DDL**, sans effet sur le contrat : `failed` exige `error_code` ; à partir de `awaiting_review`, la représentation, le moteur de conversion et le nombre de pages sont connus (R12) ; l'original, le document, le format et le créateur ne s'écrivent plus (droit `UPDATE` par colonne) ; les métadonnées d'une page ne changent qu'en `awaiting_review` (API-10) ; `created_page_id` s'écrit une fois, pendant `accepting`, et chaque page naît d'un seul aperçu.
5. **Contrôles à l'insertion en `AFTER`**, comme `block_derivative` : la politique RLS (`WITH CHECK`) répond avant, sinon une écriture inter-organisations serait refusée par `P0001` et non par la politique.

## Options écartées

- **Garder `UNIQUE (document_id)`** : interdit R13 et l'ajout à un document importé.
- **Réutiliser `awaiting_review` pendant l'archivage** : une seconde demande d'acceptation serait indiscernable d'une première, et un échec ne laisserait pas de trace d'état.
- **Ajouter `accepting` plus tard par `ALTER TYPE ... ADD VALUE`** : la valeur ne se retire pas au retour arrière (la migration ne serait plus réversible).
- **Imposer `document.origin = 'import'` en base** : le pack est ambigu (R13 dit « document importé », l'API dit « document non scellé ») ; la base ne refuse que le scellé (INV-10), le service d'E7.3 tranchera avec une règle explicite.

## Conséquences (code, données, migration, réversibilité)

- Migration `e7_1_private_import`, réversible (up/down testé) ; aucune donnée existante.
- `DATABASE_DESIGN.md` §11 et `DOMAIN_MODEL.md` §6.3 sont alignés ; `uq_imported_file_document` n'existe pas.
- Les buckets de la représentation et de l'aperçu sont laissés à E7.2 : la base vérifie seulement l'organisation et le rôle (`import_rendition`, `thumbnail`).
- Le dépôt (`repositories/`) et les services naissent en E7.3 ; aucune opération de journal n'est ajoutée en E7.1 (`IMPORT_UPLOADED`, `IMPORT_ACCEPTED`, `IMPORT_REJECTED` en E7.3).
- Si Gael tranche autrement sur le point 1 ou 2, un nouvel ADR remplace celui-ci ; une valeur d'enum ne se retire pas, un état inutilisé resterait donc dans le type.
