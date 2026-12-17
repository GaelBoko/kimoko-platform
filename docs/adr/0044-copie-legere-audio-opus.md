# 0044 — Copie légère audio en Opus

- Statut : proposé
- Date : 15/12/2026
- Tâche : E6.3b
- Règles concernées : H-20, INV-1, INV-6 ; complète l'ADR [0043](0043-derives-miniatures-et-versions-legeres.md)

## Contexte

E6.3a a posé la table `block_derivative` et les dérivés des images et des PDF. E6.3b ajoute la copie légère des enregistrements (`audio`), pour une écoute à distance ou hors connexion sans toucher à l'original (H-20, INV-1). Les cinq choix suivants ont été validés par Gael le 15/12/2026.

## Décision

1. **Aucune migration** : la copie audio est un `light_copy` (type de `block_derivative`, rôle de fichier `light_copy`, bucket `derivatives`) ; le type de média (`audio/ogg`) et l'extension (`.opus`) la distinguent d'une copie d'image. Le moteur est `ffmpeg-libopus`, la version celle de ffmpeg suivie de la révision de nos paramètres.
2. **Opus à 48 kbps** (dossier technique), dans un conteneur Ogg, avec les canaux de l'original (mono ou stéréo, deux au plus ; plus de deux canaux sont mélangés en stéréo), échantillonné à 48 kHz. Aucune étiquette, aucun chapitre ni aucune pochette de l'original n'est copié (`-map_metadata -1`, `-map_chapters -1`, `-vn`) ; `+bitexact` rend la sortie reproductible.
3. **Une copie plus lourde que l'original n'est pas gardée** (`keeps_light_audio`) : aucune ligne, aucun fichier, comme une image plus petite que la version légère. Conséquence : un nouveau passage la recalcule.
4. **Pas de plafond de durée** (la taille est déjà bornée au téléversement) ; encodage borné à 600 s, le processus est tué au-delà (aucun dérivé, sans erreur).
5. **Encodeur séparé** `OpusDerivatives` (protocole `AudioReducer`) à côté de `WebpDerivatives` : le protocole `DerivativeMaker` des images ne change pas. `ffmpeg` est lancé par `subprocess.run` dans un fil, entrée sur stdin, sortie sur stdout, environnement réduit à `PATH`, sans fichier temporaire. Un ffmpeg absent ou sans `libopus` est un défaut de l'image (`RuntimeError`, la tâche est rejouée) ; il n'est interrogé que si la page a un enregistrement.

## Options écartées

- **Nouveau type `audio_light`** : migration et extension de l'énumération des rôles pour un gain de lisibilité.
- **Forcer le mono** : plus léger pour la voix, mais abîme un enregistrement musical.
- **Plafond d'une heure comme la transcription** : la transcription est limitée par le temps de calcul du modèle ; l'encodage Opus est bien plus rapide que le temps réel.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration ni dépendance Python ; l'image `-ingest` contient déjà ffmpeg (E6.1d). Le paquet Debian inclut `libopus` : à vérifier à la première construction de l'image.
- Un enregistrement dans un conteneur dont l'index est en fin de fichier (MP4/M4A) passe mal sur un tube : même limite que la transcription.
- Comme les autres dérivés, ces fichiers seront à purger par E12.
- Réversible : relancer avec un autre ffmpeg ajoute une ligne sans toucher au scellé.
