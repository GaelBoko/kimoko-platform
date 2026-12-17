# 0048 — Conversion des imports : LibreOffice seul, pages en `working`, échanges par événements

- Statut : proposé
- Date : 17/12/2026
- Tâche : E7.2 (E7.2a)
- Règles concernées : R10 à R13, H-19, H-20, INV-1, INV-5 ; SEC-07, SEC-09 ; complète les ADR [0029](0029-representation-archivable-pdfa-et-outils-dans-l-image-principale.md) et [0047](0047-import-etats-et-un-import-actif-par-document.md)

## Contexte

E7.2 convertit un fichier importé en pages (bureautique, PDF, image, ZIP d'images). Le dossier technique (§8.5) et `DEPLOYMENT.md` §4 prévoient dans `worker-ingest` LibreOffice, OCRmyPDF, Ghostscript, qpdf, exiftool et mat2. Mais l'ADR 0029 (accepté) a déjà décidé que le PDF/A-3b est produit par Kimoko à l'archivage (WeasyPrint puis veraPDF, fichiers d'origine joints tels quels) et que le texte est lu après l'archivage (H-20). Ce que l'image contenait avant E7.2a : `libmagic`, ffmpeg, Tesseract (`fra`) et le modèle Whisper. Gael a validé les cinq décisions ci-dessous le 17/12/2026.

## Décision

1. **D1 — LibreOffice seul.** `worker-ingest` reçoit LibreOffice headless (Debian bookworm, 7.4.7, MPL 2.0 : Writer, Calc, Impress), `fonts-liberation` (métriques de Word) et `fonts-noto-core` (sans CJK, comme l'API). Ni OCRmyPDF, ni Ghostscript (AGPL), ni qpdf, ni exiftool, ni mat2 : le découpage utilise `pypdf`, les miniatures `pypdfium2` et Pillow (E6.3a), déjà présents. Si E10 ou E11 a besoin de nettoyer des métadonnées pour la copie publique, ce sera une décision de leur ADR.
2. **D2 — Échanges par événements.** `ingestion` et `archiving` sont des couches sœurs : `ingestion` convertit, dépose les fichiers (par `storage.api`) et émet `ImportConverted` ou `ImportConversionFailed` ; `archiving` applique le résultat à ses tables (états de l'ADR 0047, aperçus). Les événements sont créés en E7.2c.
3. **D3 — Trois tâches** : E7.2a (image et mesures, cette tâche), E7.2b (règles pures et fournisseurs de conversion), E7.2c (tâche `ingestion.convert_import`, événements, journal).
4. **D4 — Limites par défaut**, en paramètres d'organisation : 1 000 pages par import, 300 s par fichier (processus tué au-delà), un TIFF à plusieurs pages est refusé. Limites du ZIP : SECURITY_MODEL §12.3 (SEC-09). Nouvelle hypothèse à numéroter avec E7.2b, isolée dans `organization.settings`.
5. **D5 — Stockage** : la représentation de chaque page dans `working` (copiée en bloc à l'acceptation, E7.3), la miniature dans `derivatives`, chiffrées avec la clé de l'organisation (comme E6.3a).
6. **Profil LibreOffice sans macros** : `backend/docker/libreoffice/user/registrymodifications.xcu` (niveau de sécurité 3, exécution des macros désactivée, liens jamais mis à jour), copié en lecture seule dans l'image ; chaque conversion en prend une copie dans le dossier temporaire de la tâche (`-env:UserInstallation`), avec `HOME` et `XDG_CACHE_HOME` pointés vers ce dossier. La construction de l'image convertit un petit document en PDF, sous l'utilisateur non root, et échoue sinon.

## Mesures (E7.2a, conteneur à 2 CPU et 1 Go, sans réseau, système de fichiers en lecture seule, profil neuf à chaque conversion)

| Fichier fictif | Temps | Pages | Pic de mémoire |
|---|---|---|---|
| `.docx` (5 pages) | 4,0 s | 5 | 168 Mio |
| `.odt` (5 pages) | 3,2 s | 5 | 170 Mio |
| `.xlsx` (1 500 lignes) | 3,8 s | 29 | 166 Mio |
| `.pptx` (5 diapositives) | 3,2 s | 5 | 166 Mio |

Image `kimoko-backend-ingest` : 2,79 Go avant, **3,4 Go** après (+0,6 Go). Accents : dans le PDF du `.docx`, le texte extrait retrouve « Élise », « François », « Procès-verbal », « décision », « près », « l'unanimité », la police Liberation Serif y est intégrée et aucun caractère de remplacement n'apparaît (le rendu visuel n'a pas été contrôlé à l'œil). Un classeur peut donner beaucoup de pages (29 pour 1 500 lignes) : la limite de 1 000 pages du point 4 en tient compte.

## Limite constatée

**Le blocage des macros n'est pas démontré.** Un ODT portant une macro Basic liée à l'ouverture n'a pas été exécuté, ni avec le profil de l'image, ni avec un profil témoin qui les autorise : l'essai témoin n'a donc pas valeur de preuve (deux constructions du fichier piégé ; la conversion en ligne de commande ne déclenche peut-être pas cet évènement). Le profil applique les réglages documentés de LibreOffice, et le conteneur n'a ni réseau ni droits ; un test fiable (par exemple par UNO) est à écrire en E7.2b, avant que le fournisseur ne soit branché à des fichiers de l'extérieur.

## Options écartées

- **OCRmyPDF et Ghostscript à l'import** : produiraient un PDF/A que l'archivage refait de toute façon (ADR 0029), et OCRmyPDF dépend de Ghostscript (AGPL).
- **Déplacer les tables d'import vers `ingestion`** : contredit `ARCHITECTURE.md` (ADR 0047).
- **Découper les PDF avec qpdf** : un outil de plus pour ce que `pypdf` fait déjà.

## Conséquences (code, données, migration, réversibilité)

- `Dockerfile.ingest`, `backend/.dockerignore` (`!docker/`) et le profil LibreOffice ; aucune migration, aucun endpoint, aucune opération de journal.
- `DEPLOYMENT.md` §4 et `CLAUDE.md` §5 sont alignés : la liste des outils de `worker-ingest` ne cite plus OCRmyPDF, Ghostscript, qpdf, exiftool, mat2.
- Test `tests/security/test_ingest_image.py` : LibreOffice présent, outils écartés absents, profil sans macros, image non root.
- Fiche de recette `RCT-E7-02`.
- Réversible : retirer les paquets et le profil du Dockerfile.
