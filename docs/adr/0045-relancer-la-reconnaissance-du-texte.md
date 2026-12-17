# 0045 — Relancer la reconnaissance du texte sur demande

- Statut : proposé
- Date : 16/12/2026
- Tâche : E6.4
- Règles concernées : H-20, INV-1, INV-5, INV-6, ARCH-06 ; complète les ADR [0040](0040-texte-des-pdf-et-lecture-de-l-archive.md), [0041](0041-ocr-tesseract-des-images-et-des-pdf-scannes.md) et [0042](0042-transcription-faster-whisper.md)

## Contexte

`PageRecognition.recognize` identifie chaque passage par (bloc, moteur, version) : un moteur nouveau ajoute un texte courant, l'ancien reste, non courant. Mais la tâche ne tourne qu'une fois, sur `PageArchived`. Quand Tesseract, Whisper ou nos paramètres changent, rien ne relit les pages déjà archivées. E6.4 ajoute le déclencheur. Les cinq choix suivants ont été validés par Gael le 16/12/2026.

## Décision

1. **Commande en ligne, pas d'endpoint** : `kimoko ingestion rerun --org <slug> [--document <id> | --page <id>] [--limit N] [--dry-run]`. Aucun contrat d'API, aucun écran, aucun nouveau droit : la commande ne lit aucun contenu, elle liste des identifiants de pages archivées de l'organisation et les met en file, donc le `platform_operator` n'obtient aucun accès à un contenu privé (INV-5). Un endpoint pour l'administrateur d'organisation pourra venir plus tard.
2. **Tous les moteurs** : la tâche garde le nom `ingestion.rerun_ocr` des documents d'architecture, mais exécute `PageRecognition.recognize` en entier (texte natif, couche texte du PDF, OCR, transcription) : un moteur dont la version n'a pas changé est retrouvé et ne fait rien.
3. **Nouvel événement `PageRecognitionRequested`** (identifiants seulement, agrégat `page`) plutôt que de réémettre `PageArchived`, qui relancerait aussi les dérivés et dirait qu'une page est archivée deux fois. Ajouté au catalogue des événements.
4. **Le plus récent gagne** : le texte du nouveau moteur devient courant sans comparer sa qualité à celle de l'ancien ; l'ancien reste en base (non courant). Aucun retour en arrière automatique.
5. **Sélection** : l'organisation est obligatoire ; document ou page facultatif ; `--limit` ; `--dry-run` compte sans rien écrire ; un lot de 100 pages par transaction. Les brouillons, les pages retirées et les pages d'une autre organisation ne sont jamais mis en file.
6. **Journal** : une entrée `PAGE_RECOGNITION_REQUESTED` par page demandée (identifiant de la page seulement), acteur `system:recognition-cli`, dans la même transaction que l'événement ; les textes relus ont leurs entrées `PAGE_TEXT_RECORDED` habituelles.

## Options écartées

- **Endpoint pour l'administrateur d'organisation** : contrat, droit et écran de plus pour un besoin d'exploitation rare.
- **Réémettre `PageArchived`** : relance les dérivés, brouille l'histoire de la page.
- **Comparer la qualité** : la qualité n'est pas comparable d'un moteur à l'autre (nulle pour la couche texte d'un PDF).

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. `documents.api` expose `list_archived_page_ids` (identifiants seulement, sans droit propre : l'appelant est une commande).
- Redemander avec les mêmes moteurs ajoute des événements et des entrées de journal mais aucun texte. Une organisation de milliers de pages produit autant de tâches ; chacune ne relit aucun fichier si rien n'a changé.
- Réversible : un texte ajouté ne touche pas au scellé ; le texte précédent reste en base.
