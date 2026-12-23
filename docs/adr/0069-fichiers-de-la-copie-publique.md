# 0069 — Fichiers de la copie publique

- Statut : proposé
- Date : 23/12/2026
- Tâche : E11.2c1
- Règles concernées : R16, INV-11 ; ADR 0043, 0062, 0063, 0067

## Contexte

Le publisher doit produire les fichiers d'une page publique sans jamais copier un fichier privé tel quel (CLAUDE.md §10.2). Pour une page entière, il doit réutiliser le PDF/A archivé, nettoyé (R16). Pour un bloc image, il doit fournir une miniature et une version légère. Il doit enfin rejouer, sur chaque fichier produit, les règles qui portent sur un fichier (ADR 0062 §5). La ligne E11.2c réunissait aussi le rendu partiel et les fichiers texte, ce qui dépassait la taille d'une PR.

## Décision

1. **E11.2c est découpée** (validé par Gael) :
   - **E11.2c1** : nettoyage du PDF d'une page entière, médias des blocs image, miniature de la page, contrôles rejoués ;
   - **E11.2c2** : rendu partiel « Extrait — blocs publiés », fichiers `public_text` et `word_positions`, nettoyage des PDF de blocs servis à part.
2. **PDF d'une page entière.** `_copy_worker.clean_pdf` reconstruit le PDF page par page avec `pypdf`. Aucun élément du catalogue d'origine n'est repris :
   - propriétés, sauf le producteur posé par `pypdf` ;
   - XMP ;
   - pièces jointes (`/EmbeddedFiles`, `/AF`) ;
   - JavaScript nommé, `/OpenAction`, `/AA` ;
   - formulaires.

   Sur chaque page, `/Metadata`, `/PieceInfo`, `/AA` et `/AF` sont retirés. Toutes les annotations sont retirées, sauf les liens sans action ou d'action `/URI` ou `/GoTo`. Avant l'écriture, les objets qui ne sont plus référencés sont supprimés (`compress_identical_objects(remove_unreferenced=True)`). Sans cela, `pypdf` écrit encore leurs octets, que l'inspection ne voit pas parce qu'elle ne suit que les références : une chaîne canari placée dans un `/Metadata` de page ressortait dans la copie. La copie n'est donc plus un PDF/A-3 (ADR 0067). Un PDF chiffré, vide ou illisible est refusé (`unreadable`), de même qu'un PDF de plus de 500 pages (`too_large`). Le travail se fait dans un processus `spawn` borné à 120 s et tué s'il déborde (`timeout`), comme dans l'ADR 0043. `reused_archival_file` vaut vrai.
3. **Miniature de la page** : première page de la copie nettoyée, WebP de 320 px (ADR 0043).
4. **Médias des blocs image.** `PublicCopyMaker` réutilise `WebpDerivatives` d'ingestion, désormais exposé par `ingestion.api`, avec l'option `always_light`. Pour le public, la version légère existe toujours : 1600 px au plus, jamais agrandie. Le WebP est réencodé à partir des seuls pixels, sans EXIF, GPS ni profil. Le comportement d'E6 (`always_light=False` par défaut) ne change pas.
5. **Contrôles rejoués** (`copy_files.replay_checks`).
   - **Formats et métadonnées** : `security.formats` et `hidden_metadata.strip` tournent avec le code même du registre des règles, sur l'inspection du fichier produit, avec le rôle `public_copy`. Sous ce rôle, une pièce jointe compte comme une métadonnée cachée.
   - **Empreinte** : elle est recalculée et comparée à celle enregistrée à la fabrication (`integrity.hash`).
   - **Refus** : tout résultat autre que `passed` refuse la copie de la page (`PublicCopyError('checks_not_passed')`, INV-11). L'erreur ne contient que le code de la règle, l'issue et l'indice du fichier, jamais une valeur du fichier (DB-17).
6. **`CLEANING_POLICY_VERSION = 1`**, enregistrée dans `public_representation.cleaning_policy_version`. La copie est refaite quand cette version change (§9.13).
7. **Rien n'est écrit** : le dépôt dans le bucket `public` et les lignes `public_representation` relèvent d'E11.3.

### Écarts validés par Gael

- **Pas de `light_copy` au niveau de la page en phase 1** : il n'y a ni Ghostscript ni qpdf dans les images (ADR 0043). `pub.page.light_copy_key` reste `NULL`, et les copies légères sont celles des médias de bloc.
- **Blocs audio non traités** : ffmpeg n'est que dans `worker-ingest`, et le point ouvert de l'ADR 0067 (`skipped` non levable sur `hidden_metadata.strip`) n'est pas tranché. Une page avec un bloc audio n'a donc pas de copie.

### Limite connue

Les métadonnées XMP éventuelles des images incluses dans les ressources d'une page PDF ne sont pas parcourues. L'inspection ne les lit pas non plus : un tel fichier passerait les contrôles rejoués.

## Options écartées

- **Copier le fichier archivé ou un dérivé privé tel quel** : interdit par §10.2, et le PDF/A garde auteur, XMP et pièces jointes.
- **Modifier le PDF d'origine avec `clone_from`** : le catalogue entier (noms, actions, formulaires) suivrait, et il faudrait énumérer ce qu'on retire au lieu de choisir ce qu'on garde.
- **exiftool, qpdf, mat2** : aucun n'est dans une image (ADR 0067) ; `pypdf` et Pillow suffisent.
- **Écrire un contrôle propre à la copie** : deux codes pour la même règle divergeraient ; le registre est réutilisé.
- **Une seule PR pour E11.2c** : bien au-delà de 600 lignes.

## Conséquences (code, données, migration, réversibilité)

- Code :
  - `publication/domain/copy_files.py` (pur) ;
  - `publication/providers/_copy_worker.py` et `public_copy_maker.py` ;
  - `ingestion.api` exporte `WebpDerivatives`, `Derivative`, `DerivativeKind`, `DerivativeError` et `MAX_PIXELS`, et `from_image` accepte `always_light`. L'arête `publication → ingestion` existait déjà (ADR 0062).
- Données et migration : aucune.
- Réversibilité : un changement de règle de nettoyage passe par une nouvelle `CLEANING_POLICY_VERSION` et la régénération des copies ; aucune copie n'est encore publiée.
