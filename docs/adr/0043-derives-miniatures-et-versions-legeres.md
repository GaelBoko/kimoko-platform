# 0043 — Dérivés d'une page : miniatures et versions légères

- Statut : proposé ; point 6 partiellement remplacé par [0091](0091-effacement-cryptographique-d-une-page-retiree.md) (les dérivés d'une page à clé effacée sont supprimés)
- Date : 15/12/2026
- Tâche : E6.3a
- Règles concernées : H-20, INV-1, INV-6, DB-06 ; complète les ADR [0040](0040-texte-des-pdf-et-lecture-de-l-archive.md) et [0041](0041-ocr-tesseract-des-images-et-des-pdf-scannes.md)

## Contexte

E6.3 produit, pour chaque page archivée, des copies réduites de ses fichiers : miniatures, versions légères, audio Opus. Ce sont des dérivés recalculables (H-20), jamais une partie du scellé. E6.3a traite les images et les PDF ; l'audio (E6.3b) vient ensuite. Les cinq choix suivants ont été validés par Gael le 15/12/2026.

## Décision

1. **Table `block_derivative`** (migration `e6_3a_private_block_derivative`) : le DDL de référence ne reliait aucun dérivé à son bloc, alors que la visionneuse (E9) et le publisher (E8) doivent savoir quel fichier est la miniature de quel bloc. Une ligne par bloc, type (`thumbnail`, `light_copy`), moteur et version, avec l'empreinte du fichier scellé d'où le dérivé a été fait. Ajout seul (`SELECT`, `INSERT`) ; trigger de cohérence ; `uq_block_derivative_run` rend la tâche idempotente. Pas de colonne `is_current` : un moteur plus récent ajoute une ligne, le lecteur prend la plus récente d'un type.
2. **Images** : miniature de 320 px sur le grand côté, version légère de 1600 px **seulement si l'image est plus grande** (jamais agrandie). **PDF** : miniature de la première page seulement (`pypdfium2`, comme l'OCR) ; pas de « PDF compressé », qui demanderait Ghostscript ou qpdf, absents de l'image `-ingest` : la visionneuse affichera le PDF d'origine.
3. **WebP seulement** (Pillow, qualité 75 pour la miniature, 80 pour la version légère) ; pas d'AVIF, qui demande une bibliothèque de plus.
4. **Aucune métadonnée de l'original** : le WebP est encodé à partir des pixels seulement (ni EXIF, ni GPS, ni profil de couleur). L'orientation EXIF est appliquée avant. La transparence est conservée. Une image animée ne donne que sa première image.
5. **Décodage dans un processus séparé** à durée bornée (120 s), `spawn`, comme l'OCR et le texte des PDF ; plafond de 50 millions de pixels, vérifié sur l'en-tête avant tout décodage. Une image ou un PDF illisible, trop grand ou trop lent ne donne aucun dérivé, sans erreur ; un magasin ou un service de clés injoignable fait échouer la tâche.
6. **Stockage** : bucket `derivatives`, chiffrement par la clé de l'organisation (le dérivé n'est pas scellé et doit survivre à un effacement cryptographique de la page), clé adressée par contenu `{org}/{page}/{role}/{sha256}.webp`, déclaré `clean` (fait ici à partir d'un fichier analysé avant l'archivage).
7. **Lecture de l'archive** : la lecture du fichier scellé (clé de la page, empreinte comparée) est extraite de `PageRecognition` dans `SealedReader`, partagée avec les dérivés : un objet altéré n'est jamais réduit, il est signalé comme le fait `FixityService` (`FixityFailed`).
8. **Tâche** `ingestion.make_derivatives` (file `ingest`), abonnée à `PageArchived` par son nom comme `recognize_page` ; acteur `system:derivatives`. **Journal** : une entrée `PAGE_DERIVATIVE_RECORDED` par dérivé (identifiants, type, moteur et version ; jamais de contenu), ajoutée au catalogue (`DOMAIN_MODEL.md` §12).

## Options écartées

- **`file_object.format_details` pour relier le dérivé au bloc** : recherche par JSON, sans index ni contrainte.
- **PDF compressé** : outil de plus dans l'image pour un résultat que PDF.js sait déjà afficher.
- **Agrandir les petites images** : un dérivé ne doit jamais prétendre à plus que l'original.

## Conséquences (code, données, migration, réversibilité)

- Une migration réversible ; aucune dépendance nouvelle (`pillow` et `pypdfium2` sont déjà là).
- Aucun endpoint : la lecture des dérivés (téléchargement par `FileDownloads`) viendra avec la visionneuse (E9) ; le dépôt sait déjà relire les plus récents d'une page (`latest_of_page`).
- Une page retirée ou effacée (E12) devra purger ces fichiers, comme ceux de l'OCR : leur clé contient l'identifiant de la page.
- E6.3b ajoutera l'audio Opus 48 kbps (ffmpeg) sur la même table.
- Réversible : relancer avec une autre version ajoute une ligne sans toucher au scellé.
