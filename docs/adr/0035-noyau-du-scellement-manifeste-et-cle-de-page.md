# 0035 — Noyau du scellement : manifeste complété, clé de page, copies d'archive

- Statut : proposé
- Date : 09/12/2026
- Tâche : E5.4b
- Règles concernées : INV-1, INV-2, INV-6, R5, H-20, ADR 0028, 0031, 0033

## Contexte

`dossier-technique.md` §6.6 décrit le manifeste par un exemple et `DATABASE_DESIGN.md` §14 écrit que la ligne `page_key` « existe dès le brouillon ». L'ADR 0031 a pourtant écarté d'enregistrer la clé avant l'écriture des objets (une clé resterait attachée à un brouillon, qui doit rester supprimable). Le service `PageSealer` (E5.4b) doit trancher ces points avant que l'endpoint d'archivage (E5.4c) s'y appuie.

## Décision

1. **Manifeste, champs ajoutés** à l'exemple du §6.6, parce que tout contenu scellé doit être couvert par l'empreinte : `caption` de chaque bloc ; `locator` de chaque lien de source ; pour un consentement, `block_position` (null = la page) et `proof_sha256` (ADR 0031, point 4). Seuls les consentements **valides** au moment du scellement y figurent. `import_original` reste `null` jusqu'à l'epic d'import.
2. **Empreinte d'un bloc texte** : SHA-256 de `canonical_json({"plain": NFC(text_plain), "doc": ProseMirror})`. Le statut, le niveau de validation et le texte reconnu (H-20) restent hors du manifeste.
3. **`software.renderer`** vaut `weasyprint-<version>`, fourni par le câblage (le processus d'API de l'image a la bibliothèque, l'hôte de développement non) ; `archival_rendition.verapdf` vaut `passed`, l'aperçu n'existant que si la validation a réussi (INV-11). `sealed_by` porte le nom affiché et l'ORCID du membre.
4. **`page_key` est insérée dans la transaction d'archivage**, pas au brouillon (ADR 0031). `DATABASE_DESIGN.md` §14 est corrigé. La clé de page est générée en mémoire avant l'écriture des objets ; si la transaction échoue, les objets écrits sont des orphelins illisibles, remplacés au prochain essai (ADR 0028, 0031).
5. **Copies** : chaque fichier de bloc et le PDF/A d'aperçu sont déchiffrés (clé d'organisation), vérifiés (SHA-256 relu égal à l'enregistrement, sinon `INTERNAL_ERROR`) et réécrits sous la clé de page dans `archive`, à la clé `{org}/{doc}/{page}/{role}/{sha256}.{ext}`. Un fichier utilisé par deux blocs est copié une fois. **`block.file_id` est repointé** vers la copie d'archive avant le passage de la page à `archived` ; les copies de `working` restent en place (point ouvert : leur purge relève du balayage d'E5.7).
6. **Canonicalisation hors du domaine** : `domain/` ne peut importer que `core.ids`, `core.clock` et `core.errors`. Le domaine construit les valeurs JSON (`draft_document`, `build_manifest`) ; `services/fingerprints.py` les sérialise en RFC 8785 et les hache. `draft_hash` passe de `json.dumps` à RFC 8785 (écart connu d'E5.3).

## Options écartées

- **`page_key` au brouillon** : écarté par l'ADR 0031.
- **Laisser le bloc pointer sur `working`** : le fichier de la page scellée resterait sous la clé d'organisation, hors de l'effacement cryptographique de la page (H-02).
- **Manifeste identique à l'exemple** : légendes, localisateurs et empreintes de preuves resteraient modifiables sans que le sceau le détecte.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. `documents.api` gagne `reserve_page_number` et `mark_page_archived` (opération réservée, ARCH-01), `identity.api` gagne `signatory`, `storage` gagne `FileService.find`.
- E5.4c ajoute : vérification du jeton, état du document, `outbox(PageArchived)`, endpoint, tests d'invariants par l'API.
- Réversibilité : un manifeste scellé ne change jamais ; un futur `manifest_version` 2 pourra ajouter des champs.
