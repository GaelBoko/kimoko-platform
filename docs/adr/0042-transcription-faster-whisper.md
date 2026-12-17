# 0042 — Transcription des enregistrements par faster-whisper

- Statut : proposé
- Date : 13/12/2026
- Tâche : E6.1d
- Règles concernées : H-20, INV-1, INV-6, DB-06, DB-14 ; complète les ADR [0040](0040-texte-des-pdf-et-lecture-de-l-archive.md) et [0041](0041-ocr-tesseract-des-images-et-des-pdf-scannes.md)

## Contexte

E6.1d transcrit les blocs `audio` d'une page archivée, enregistre le texte dans `page_text` et les horodatages des mots dans un fichier `word_positions` lié par `page_text.layout_file_id`. Les quatre choix de ce plan ont été validés par Gael le 13/12/2026.

## Décision

1. **faster-whisper** (MIT), modèle **`small`**, calcul `int8` sur CPU, un fil (`cpu_threads=1`), `word_timestamps=True`, détection automatique de la langue, filtre de silence (VAD). Le modèle se règle par `WHISPER_MODEL` (`WHISPER_MODEL_DIR` pour son dossier), comme `CLAMAV_*` : variables propres à une brique technique, sans préfixe `KIMOKO_`.
2. **Dépendance** dans le groupe `ingest` de `pyproject.toml` (avec `ctranslate2` et `onnxruntime`), installé seulement dans l'image `worker-ingest` ; hors du groupe `dev` : les tests utilisent un moteur factice. Sans la bibliothèque, `version()` lève `RuntimeError` (défaut de l'image : la tâche échoue et est rejouée, aucun enregistrement n'est déclaré « sans texte » à tort).
3. **Moteur** `faster-whisper-<modèle>` (ex. `faster-whisper-small`, comme `DATABASE_DESIGN.md`), version `<version de faster-whisper>/1` : un autre modèle, une autre version ou un autre assemblage ajoute une ligne (`uq_page_text_run`), jamais une modification.
4. **Décodage par ffmpeg**, un processus par enregistrement, conteneur quelconque en entrée sur l'entrée standard, échantillons 16 kHz mono 16 bits en sortie, délai de 300 s, tué au-delà. Aucun fichier temporaire : l'audio en clair ne touche pas le disque.
5. **Plafond d'une heure** d'audio. Au-delà, **l'heure** est transcrite et le reste ne l'est pas : l'entrée de journal porte `truncated: true` (même convention que les 50 pages de l'OCR). Texte plafonné à 500 000 caractères (ADR 0040), les horodatages s'arrêtent avec le texte.
6. **Processus séparé** pour le modèle : un `ProcessPoolExecutor` `spawn` d'un seul processus qui garde le modèle chargé entre deux enregistrements, tué à l'échéance (3600 s, de l'ordre du temps réel pour `small`). Le modèle est lu avec `local_files_only` : jamais de téléchargement à l'exécution (§10.3).
7. **Horodatages** : fichier `word_positions` (JSON, `unit: "second"`, `language`, `duration`, mots `{i, t, s, e, p, o}` : rang, texte, début, fin, probabilité, décalage dans `plain_text`), chiffré avec la clé de l'organisation, bucket `derivatives`, `clean`, comme ADR 0041. Le rôle `transcript` n'est pas utilisé : le texte est dans `page_text`.
8. **Qualité** : probabilité moyenne des mots, de 0 à 1. **Texte** : mots séparés par un espace, segments par un saut de ligne.
9. **Image** : `ffmpeg` et le modèle sont dans `Dockerfile.ingest`. Le même changement ajoute `tesseract-ocr` et `tesseract-ocr-fra`, que l'ADR 0041 annonçait mais que E6.1c n'avait pas inscrits au Dockerfile.

## Options écartées

- **Laisser faster-whisper décoder** (PyAV) : un décodage non borné par notre délai, et pas de plafond de durée avant le travail.
- **Fichier temporaire pour ffmpeg** : des conteneurs comme MP4 dont l'index est en fin de fichier lisent mieux sur disque, mais l'audio en clair y serait écrit. À rouvrir si des enregistrements réels échouent sur l'entrée standard.
- **Modèle `medium`** : meilleur mais environ trois fois plus lent sur CPU ; réglable par `WHISPER_MODEL` si le pilote le justifie.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration, aucun endpoint, aucune opération de journal nouvelle (`PAGE_TEXT_RECORDED` existe).
- L'image `kimoko-backend-ingest` grossit (modèle `small` : environ 500 Mo, plus `ctranslate2` et `onnxruntime` ; à mesurer à la construction).
- Le modèle est téléchargé à la construction depuis Hugging Face (`Systran/faster-whisper-small`). `WHISPER_MODEL_REVISION` est épinglé sur le commit `536b0662742c02347bc0e980a01041f333bce120` (dépôt inchangé depuis le 23/11/2023, relevé le 16/12/2026) : la construction est reproductible. Changer de modèle (`WHISPER_MODEL`) impose d'épingler le commit de ce modèle.
- Les horodatages n'ont pas encore de lecteur (suivi dans l'enregistrement : E9).
- Une page retirée ou effacée (E12) devra purger ces fichiers, comme ceux de l'OCR.
- Réversible : relancer avec un autre modèle ajoute une ligne sans toucher au scellé (E6.4).
