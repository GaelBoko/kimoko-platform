# 0050 — Revue d'un import : un seul rédacteur, ETag sans migration, `sacred` refusé

- Statut : proposé
- Date : 17/12/2026
- Tâche : E7.3b
- Règles concernées : R10, R12, DOM-10, INV-1, INV-5, INV-6, INV-12, H-39 ; API-03, API-10 ; complète les ADR [0047](0047-import-etats-et-un-import-actif-par-document.md) et [0049](0049-import-garde-macros-et-evenements-de-conversion.md)

## Contexte

Pendant l'état `awaiting_review`, l'auteur règle page par page le titre, la date et la sensibilité de ce qui deviendra une page archivée (DOM-10), marque chaque page « vérifiée », puis accepte (E7.3c) ou abandonne l'import. Trois points n'étaient pas fixés par le pack ; Gael les a tranchés le 17/12/2026 en retenant les trois options proposées.

## Décision

1. **Le créateur seul écrit.** `PATCH /imports/{id}/pages/{index}`, `POST …:review` et `POST /imports/{id}/reject` exigent `document.import` puis d'être le créateur de l'import. L'archiviste lit (`GET`), mais reçoit `403 FORBIDDEN_ACTION` sur une écriture ; un autre auteur ou une autre organisation reçoit `404` (INV-5) ; l'administrateur, sans `document.import`, reçoit `403` quel que soit l'identifiant.
2. **`sacred` est refusé dès la revue** : `422 VALIDATION_ERROR`, champ `sensitivity`, code `SACRED_NOT_ALLOWED` (INV-12). Une page sacrée ne passe pas par un import ; l'auteur la saisit à la main. Un niveau inconnu, ou `sensitivity: null`, est refusé de la même façon (`INVALID`).
3. **ETag sans migration.** L'aperçu n'a pas de `updated_at`. L'ETag fort est un condensé SHA-256 (32 premiers hexadécimaux) de `(import, index, title, date_start, date_end, date_precision, sensitivity, reviewed)` : `page_etag` (`archiving/domain/imports.py`). Il est dans le champ `etag` de chaque élément de `GET /imports/{id}/pages` et dans l'en-tête `ETag` des réponses du `PATCH` et de `:review`. `reviewed` en fait partie : un `PATCH` et une revue qui se croisent sont détectés (`412 VERSION_CONFLICT`). Sans `If-Match`, `428`. Le verrou est pris dans l'ordre import puis aperçu (`FOR UPDATE`).
4. 🟡 **HYPOTHÈSE H-39 : toute modification remet la page à « non vérifiée ».** Un `PATCH` qui change au moins un champ pose `reviewed = false` ; un `PATCH` qui ne change rien n'écrit rien, ne journalise rien et laisse `reviewed`. Isolée dans `ImportService.update_page`. Si Gael préfère conserver la revue après une retouche, un ADR remplace celle-ci.
5. **`:review` est idempotent** : une page déjà vérifiée ne produit ni écriture ni entrée de journal. Sans `If-Match` (le contrat ne l'exige pas) ; rien n'est modifié que `reviewed`.
6. **Rejet** : `awaiting_review → rejected` ; aucune page n'est créée (INV-1), le document reste en construction et peut recevoir un autre import (R13, l'index partiel ne compte plus l'import terminé). Hors `awaiting_review` : `409 IMPORT_NOT_REVIEWABLE`, y compris pour un second rejet. La purge de l'original dans `working` après 30 jours relève de la purge d'ADR 0038 et n'est pas ajoutée ici.
7. **Journal** (nouvelles opérations, ajoutées au catalogue) : `IMPORT_PAGE_EDITED` (`page_index`, noms des champs modifiés seulement), `IMPORT_PAGE_REVIEWED` (`page_index`), `IMPORT_REJECTED` (aucun détail). Jamais de titre ni de date (INV-6).

## Options écartées

- **Archiviste qui modifie aussi** : écart au contrat documenté, sans besoin exprimé en phase 1 ; plus facile à ouvrir plus tard qu'à refermer.
- **Accepter `sacred` à la revue** et bloquer plus tard : une page sacrée entrerait dans le flux d'archivage et de publication.
- **Colonne `version` ou `updated_at` sur `import_page_preview`** : une migration pour une table qui ne vit que le temps d'une revue ; le condensé suffit.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration : les colonnes et le trigger `trg_import_page_preview_consistency` (métadonnées modifiables en `awaiting_review` seulement) existent depuis E7.1.
- Contrat : `ImportPageOut.etag`, `PATCH`, `:review`, `reject` ; `contracts/openapi-private.json` régénéré. `API_SPECIFICATION.md` §8.6 et `DOMAIN_MODEL.md` (catalogue du journal) alignés.
- Changer le contenu du condensé invalide les `If-Match` en vol : sans conséquence, la page se relit.
