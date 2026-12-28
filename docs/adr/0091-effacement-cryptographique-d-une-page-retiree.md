# 0091 — Effacement cryptographique d'une page retirée et de ce qui en est dérivé

- Statut : proposé
- Date : 28/12/2026
- Tâche : E12.4c
- Règles concernées : H-02, H-20, DB-15, INV-1, INV-4, INV-6 ; remplace le point 6 de l'ADR [0043](0043-derives-miniatures-et-versions-legeres.md) (« le dérivé doit survivre à un effacement cryptographique de la page ») ; complète les ADR [0088](0088-demande-de-retrait-d-une-page-et-double-validation.md), [0089](0089-execution-du-retrait-d-une-page.md) et [0090](0090-mention-publique-d-une-page-retiree.md)

## Contexte

Depuis E12.4b, la seconde approbation d'une demande de retrait exécute le retrait et émet `PageWithdrawn` (avec `crypto_shred`). Le pack prévoit le handler `storage.on_page_withdrawn` (`ARCHITECTURE.md` §10.3) : « destruction de la clé de page », journal `PAGE_CRYPTO_SHREDDED`. La base l'autorisait déjà sur n'importe quelle page qui a une clé (`trg_page_key_shred_once`, E5.4a : `wrapped_dek` non NULL → NULL, une fois).

Le texte reconnu (`page_text`, qui est aussi l'index plein texte privé), les positions des mots et les dérivés (`block_derivative` : miniatures, versions légères, audio) sont chiffrés avec la clé de l'**organisation** (H-20, ADR 0043). Détruire la clé de la page les laisse lisibles. La décision A de Gael (28/12/2026) les fait supprimer avec la clé.

## Décision

1. **Handler `storage.on_page_withdrawn`** (file `default`), après le commit du retrait. Il ne fait rien si la demande n'exige pas l'effacement (`crypto_shred = false`). Sinon, dans une transaction : `page_key.wrapped_dek` passe à NULL (`shredded_at`, `shredded_by` = la personne qui a donné la seconde approbation, celle qui a exécuté le retrait), journal `PAGE_CRYPTO_SHREDDED` (`withdrawal_id`, `document_id`), évènement `PageCryptoShredded` (`page_id`, `withdrawal_id`). Acteur du journal : `system:crypto-shred`. Rejoué, il trouve la clé effacée et ne fait rien. `storage` ne connaît pas `PageWithdrawn` (couche supérieure) : il le cherche par son nom dans le registre des évènements, comme `ingestion` pour `PageArchived`.
2. **La base n'efface que la clé prévue** : `trg_page_key_shred_allowed` (AFTER UPDATE, après les contraintes de la ligne) refuse l'effacement (`page_key_shred_refused`) si la page n'est pas `withdrawn` ou si aucune demande exécutée de la page ne porte `crypto_shred`. Le propriétaire des tables y est soumis aussi.
3. **Décision A** : le handler `ingestion.on_page_crypto_shredded` (file `default`, sur `PageCryptoShredded`) supprime, dans une transaction, le texte reconnu et les dérivés de la page, puis les objets correspondants du bucket `derivatives` (en dernier : un échec annule les suppressions de lignes et la tâche est rejouée ; un objet déjà absent n'est pas une erreur). Journal `PAGE_DERIVATIVES_ERASED` (`withdrawal_id`, nombres de textes, de dérivés et de fichiers). Nouveau droit `DELETE` d'`app_rw` sur `page_text` et `block_derivative`, limité par `trg_page_text_erasure` et `trg_block_derivative_erasure` aux pages `withdrawn` dont la clé est effacée (`derived_erasure_refused` sinon).
4. **Les fiches des fichiers restent** (`file_object`, aucune suppression d'une fiche, E3.1) : un identifiant, une taille et une empreinte, jamais le contenu.
5. **La quarantaine se ferme** : après l'effacement, plus personne ne lit la page, approbateurs compris. `GET /pages/{id}` rend la mention avec `withdrawal.content_erased = true` et `quarantine_read = false` ; les fichiers de la page répondent `404`. Aucune erreur 500 : la clé n'est jamais demandée.
6. **Bucket `archive` intact** (INV-1, Object Lock) : ses objets restent, illisibles sans la clé. Le scellé (`page_seal`, `sealed_hash`) et le journal restent. La vérification du scellement ne s'applique pas à une page retirée (E5.8 : `read_sealed_content` ne rend rien pour elle) : aucune « rupture d'intégrité » n'est signalée.

## Ce qui reste après l'effacement (limites, à trancher par Gael)

- **Le texte des blocs `text` et les légendes** (`block.text_content`, `text_plain`, `caption`) sont dans la base en clair, sous RLS. `block` est une table scellée (INV-1 : trigger `trg_a_block_immutable`) : les vider demanderait d'affaiblir la garantie structurelle d'INV-1 pour les pages retirées. **Non fait ici** (règle d'arrêt de `CLAUDE.md` §3) : l'effacement est donc complet pour les fichiers (images, PDF, audio, manifeste, PDF/A) mais **pas pour le texte saisi dans les blocs**. Options pour un prochain ADR : chiffrer le texte des blocs archivés avec la clé de la page, ou autoriser, par un trigger strict, la mise à NULL du texte d'une page `withdrawn` à clé effacée.
- **Les sauvegardes** (pgBackRest) gardent l'ancienne `wrapped_dek` jusqu'à la fin de leur rétention ; tant que la KEK de l'organisation existe, une restauration ancienne relirait la page. Le runbook le dit.
- La mention publique, le numéro, l'empreinte, la demande de retrait et le journal restent (H-02).

## Options écartées

- **Un seul handler `storage` qui supprime aussi les dérivés** : `storage` ne connaît pas les tables d'`ingestion` (couche supérieure) ; l'évènement `PageCryptoShredded` garde chaque module maître de ses tables et ordonne les deux étapes (les dérivés ne partent qu'une fois la clé effacée).
- **Deux handlers indépendants sur `PageWithdrawn`** : aucun ordre garanti ; la base refuserait la suppression des dérivés avant celle de la clé.
- **Supprimer aussi les fiches `file_object`** : contraire à E3.1, et rien de lisible n'y reste.
- **Détruire une clé chez OpenBao** : la KEK est par organisation ; la clé de la page n'existait que sous forme enveloppée dans `page_key`.

## Conséquences (code, données, migration, réversibilité)

- Migration `e12_4c_private_crypto_shred` : deux fonctions, trois triggers, `GRANT DELETE` sur `page_text` et `block_derivative`. Réversible (le downgrade retire droits et triggers) ; un effacement fait est **irréversible**.
- Contrat privé : champ `content_erased` (facultatif, défaut `false`) dans `withdrawal` de `GET /pages/{id}`.
- Journal : `PAGE_DERIVATIVES_ERASED` ajouté au catalogue ; `PAGE_CRYPTO_SHREDDED` utilisé pour la première fois.
- Runbook `docs/runbooks/effacement-cryptographique.md`.
