# RCT-E12-16 — Effacement cryptographique d'une page retirée

| | |
|---|---|
| Tâche | E12.4c |
| Version minimale | `main` après fusion d'E12.4c |
| Durée | ~25 min |
| Règles vérifiées | H-02, DB-15, INV-1, INV-6, INV-9, ADR 0091 |

## Objectif

Vérifier qu'un retrait demandé avec effacement détruit la clé de la page, supprime son texte reconnu et ses dérivés, vide le texte saisi de ses blocs (option 2), ferme la quarantaine aux approbateurs eux-mêmes, et ne touche ni au bucket `archive`, ni au numéro, ni à l'empreinte. Vérifier qu'un retrait sans effacement garde la clé.

## Prérequis

- `make dev`, `make migrate` et `make seed` ; les workers `default` et `ingest` tournent.
- Ben (auteur), Dan (`org_admin`) et Cleo (archiviste), Dan et Cleo avec un second facteur (RCT-E12-10).
- Un document de Ben avec deux pages archivées, chacune avec une image, dont le texte reconnu et les miniatures sont faits (RCT-E6-01) :
  - la page 1 porte le texte `canarie124c` dans un bloc de texte et dans la légende de son image ;
  - la page 2 sert de témoin.
- Raccourcis : `API`, `SQL_PRIV` comme dans RCT-E12-02 ; `TOKEN_<prénom>` le jeton de chacun ; la console MinIO de dev pour regarder les buckets `archive` et `derivatives`.

## Données

Fictives.

## Étapes

| N° | Action | Résultat attendu | OK/KO | Observé |
|---|---|---|---|---|
| 1 | Ben demande le retrait de la page 1 avec `reason_code` = `personal_data` et `crypto_shred` = `true` ; Dan puis Cleo l'approuvent (RCT-E12-10) | La seconde approbation répond `executed` ; la page 1 est `withdrawn`. | | |
| 2 | Attendre quelques secondes, puis `$SQL_PRIV "SELECT wrapped_dek IS NULL, shredded_at IS NOT NULL, shredded_by FROM app.page_key WHERE page_id = '<page 1>'"` | `t`, `t`, l'identifiant de Cleo (seconde approbation). | | |
| 3 | `$SQL_PRIV "SELECT operation, details FROM app.audit_log WHERE operation IN ('PAGE_CRYPTO_SHREDDED','PAGE_DERIVATIVES_ERASED') ORDER BY seq"` | Une ligne de chaque : `withdrawal_id`, `document_id` ; puis `withdrawal_id` et les nombres de blocs vidés (`blocks`), de textes, dérivés et fichiers. Aucun texte. | | |
| 4 | `$SQL_PRIV "SELECT (SELECT count(*) FROM app.page_text WHERE page_id = '<page 1>'), (SELECT count(*) FROM app.block_derivative WHERE page_id = '<page 1>')"` | `0`, `0`. Pour la page 2 : inchangés. | | |
| 4b | `$SQL_PRIV "SELECT type, text_content, text_plain, caption FROM app.block WHERE page_id = '<page 1>' ORDER BY position"` puis `$SQL_PRIV "SELECT count(*) FROM app.block WHERE row_to_json(block)::text LIKE '%canarie124c%'"` | Bloc de texte : `{"type": "doc", "content": []}`, NULL, NULL ; image : NULL, NULL, NULL (son fichier reste). Compte : `0`. Page 2 : texte et légende intacts. | | |
| 5 | Console MinIO : bucket `derivatives`, préfixe `<org>/<page 1>/` | Vide. Celui de la page 2 est intact. | | |
| 6 | Console MinIO : bucket `archive`, objets de la page 1 | Toujours là (Object Lock, INV-1), illisibles sans la clé. | | |
| 7 | Dan puis Cleo : `GET $API/pages/<page 1>` | `200`, `withdrawal.content_erased` = `true`, `quarantine_read` = `false`, `blocks` vide ; `canarie124c` absent. Aucune ligne `PAGE_QUARANTINE_READ` nouvelle. | | |
| 8 | Dan : lien de téléchargement de l'image de la page 1 | `404`. | | |
| 9 | `$SQL_PRIV "SELECT state, number, sealed_hash FROM app.page WHERE id = '<page 1>'"` | `withdrawn`, le même numéro, la même empreinte qu'avant. | | |
| 10 | Tenter l'effacement à la main sur la page 2 : `$SQL_PRIV "UPDATE app.page_key SET wrapped_dek = NULL, shredded_at = now(), shredded_by = '<Ben>' WHERE page_id = '<page 2>'"` | Refus `page_key_shred_refused`. | | |
| 11 | Tenter `$SQL_PRIV "DELETE FROM app.page_text WHERE page_id = '<page 2>'"` | Refus `derived_erasure_refused`. | | |
| 11b | Tenter `$SQL_PRIV "UPDATE app.block SET text_plain = NULL, caption = NULL WHERE page_id = '<page 2>'"` (page archivée) ; puis, sur la page 1 effacée, `$SQL_PRIV "UPDATE app.block SET language = 'en' WHERE page_id = '<page 1>'"` | Deux refus `page_sealed` : le vidage n'est permis qu'après l'effacement de la clé, et rien d'autre ne change (INV-1). | | |
| 12 | Retirer la page 2 **sans** effacement (`crypto_shred` = `false`), approuvée par Dan et Cleo | Clé de la page 2 intacte (`wrapped_dek` non NULL), aucune ligne `PAGE_CRYPTO_SHREDDED` nouvelle ; Dan et Cleo lisent toujours la page en quarantaine (RCT-E12-13). | | |
| 13 | `make audit-verify` | Chaîne intacte. | | |

## Exception à INV-1 (ADR 0091, point 7)

Le vidage du texte saisi des blocs est la seule écriture permise sur une page retirée, et seulement après l'effacement de sa clé (décision de Gael du 28/12/2026). Le scellé de la page (`page_seal`, `sealed_hash`, manifeste) ne change pas.

## Remise à zéro

`make reset-dev` (l'effacement est irréversible : impossible de rejouer la fiche sur les mêmes pages).

## Historique
| Date | Version | Testeur | Résultat | Remarques |
|---|---|---|---|---|
