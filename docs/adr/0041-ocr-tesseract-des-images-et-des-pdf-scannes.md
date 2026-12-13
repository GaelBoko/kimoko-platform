# 0041 — OCR Tesseract des images et des PDF scannés

- Statut : proposé
- Date : 13/12/2026
- Tâche : E6.1c
- Règles concernées : H-20, INV-1, INV-6, DB-06, DB-14 ; complète les ADR [0029](0029-representation-archivable-pdfa-et-outils.md) et [0040](0040-texte-des-pdf-et-lecture-de-l-archive.md)

## Contexte

E6.1c lit par reconnaissance optique les blocs `image` d'une page archivée et les blocs `pdf` sans couche texte (E6.1b), enregistre le texte dans `page_text` et les positions des mots dans un fichier `word_positions` lié par `page_text.layout_file_id`. Les quatre premiers choix ont été validés par Gael le 13/12/2026.

## Décision

1. **Tesseract par apt** dans `Dockerfile.ingest` (`tesseract-ocr`, `tesseract-ocr-fra`), depuis Debian bookworm : Tesseract **5.3.0** (relevé le 13/12/2026 dans un conteneur `debian:bookworm-slim`). La version n'est pas figée dans le Dockerfile : elle fait partie de l'identité d'une exécution (`page_text.engine_version = "<version>/1"`), une version différente est une nouvelle ligne, jamais une modification. L'appel direct à `tesseract` remplace OCRmyPDF, prévu par `ARCHITECTURE.md` : OCRmyPDF produit un PDF, on veut du texte et des positions.
2. **Moteur** `tesseract:fra`. Un processus `tesseract` par page, image sur l'entrée standard, sortie **hOCR**, un fil (`OMP_THREAD_LIMIT=1`), délai de 120 s par page, tué au-delà. Le service refuse de démarrer si Tesseract ou la langue `fra` manque : défaut de l'image, la tâche échoue et est rejouée, aucun document n'est déclaré « sans texte » à tort.
3. **Positions** : l'hOCR est lu par l'analyseur HTML standard (aucune entité externe) et réécrit en JSON (`version`, `pages[].words[]` : texte `t`, boîte `b` en pixels de l'image reconnue, confiance `c`, décalage `o` dans `plain_text`). Le fichier est **chiffré avec la clé de l'organisation** (pas celle de la page : c'est un dérivé hors scellé, H-20, qui doit survivre à un effacement cryptographique), dans le bucket `derivatives`, sous une clé adressée par contenu, `file_object.encryption = 'org_dek'`, **déclaré `clean`** (produit ici à partir d'un fichier déjà analysé avant son archivage) pour être servi par `FileDownloads`.
4. **Rendu des PDF scannés par `pypdfium2`** (Apache-2.0 / BSD-3, roues binaires), page en niveaux de gris à 300 dpi (moins si la page dépasse le plafond de pixels), **50 pages au plus** ; les suivantes ne sont pas lues et l'entrée de journal porte `truncated: true`. Décodage des images (Pillow) et rendu des PDF se font dans un **processus séparé** à durée bornée (120 s), comme ADR 0040 ; la première image seulement, redressée selon l'EXIF, est lue.
5. **Plafond de 50 millions de pixels** par image, vérifié sur l'en-tête avant tout décodage. Au-delà, aucun texte, sans erreur (comme un PDF illisible).
6. **Qualité** : `quality_score` = moyenne des confiances de Tesseract sur les mots lus, de 0 à 1 ; `NULL` si le moteur n'en donne aucune. **Texte** : mots séparés par un espace, lignes par un saut de ligne, paragraphes et pages par une ligne vide ; plafond de 500 000 caractères (ADR 0040), les positions s'arrêtent avec le texte.
7. **Un PDF avec couche texte n'est jamais lu par l'OCR** : la couche texte (E6.1b) prime. Un PDF dont la couche est vide passe à l'OCR. Les erreurs de lecture (`too_large`, `unreadable`, `timeout`) donnent « aucun texte » ; un moteur absent ou un magasin injoignable fait échouer la tâche.

## Options écartées

- **OCRmyPDF** : produit un PDF avec couche texte, dépendances lourdes (Ghostscript, qpdf) pour un résultat dont on ne garde que le texte.
- **Clé de la page pour le fichier de positions** : le fichier disparaîtrait avec la clé, alors que le dérivé doit pouvoir être refait sans toucher au scellé.
- **Sous-processus asyncio** : indisponible sur la boucle sélecteur de Windows (poste de développement) ; `subprocess.run` dans un fil tue le fils à l'échéance sur toutes les plateformes.
- **PaddleOCR** : plus lourd (modèles, GPU), retenu seulement en cas d'insuffisance de Tesseract (`ARCHITECTURE.md`, interface `OcrEngine`).

## Conséquences (code, données, migration, réversibilité)

- Dépendances ajoutées : `pypdfium2` (rendu), `pillow` (déjà présente via WeasyPrint, désormais déclarée). Aucune migration, aucun endpoint, aucune opération de journal nouvelle (`PAGE_TEXT_RECORDED` existe).
- L'image `kimoko-backend-ingest` grossit de quelques dizaines de Mo (Tesseract et ses données ; à mesurer à la construction).
- Le fichier de positions n'a pas encore de lecteur (surlignage : E9) ; il est téléchargeable par `FileDownloads` comme tout fichier `clean`.
- Une page retirée ou effacée (E12) devra aussi purger ces fichiers ; leur clé contient l'identifiant de la page.
- Réversible : relancer avec un autre moteur ajoute une ligne sans toucher au scellé (E6.4).
