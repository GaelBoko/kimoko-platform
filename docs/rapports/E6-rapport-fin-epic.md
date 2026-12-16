# Rapport de fin d'epic E6 — Texte reconnu et dérivés

- Date : 16/12/2026
- Branche : `epic/E6-text` (e5fea54) **plus sept branches de tâche empilées**, la dernière étant `task/E6.5-read-text` (cf2f08e). Rien n'est fusionné dans `main`.
- Rédigé par : Claude Code, pour Gael

**État : le back-end de l'epic est complet, l'epic n'est pas close.**

- **Fusion** : seules E6.2 et E6.1a sont dans `epic/E6-text`. E6.1b, E6.1c, E6.1d, E6.3a, E6.3b, E6.4 et E6.5 sont poussées en branches empilées, **sans PR ouverte** (l'outil refuse `gh pr create`).
- **Critère « surligner un mot dans la visionneuse »** : non livré côté affichage. Il relève du front et d'une visionneuse qui n'existe pas encore. Depuis E6.5, deux endpoints exposent le texte, les positions et les dérivés ; le front peut démarrer.
- **Critères sur de vrais moteurs** : le poste de développement n'a ni ffmpeg ni Tesseract. Les moteurs réels (OCR, transcription, encodage Opus) n'ont donc **jamais tourné**, seulement des moteurs factices.

Vérifications : dernière suite complète sur `task/E6.5-read-text` : 1680 tests réussis, 4 ignorés, 1 échec (voir « Écarts »). Elle a duré 2 h 08 à cause d'une mise en veille du poste.

Avancement de la phase 1 : environ 48 tâches sur 93, soit **52 %** (estimation par le même décompte que le rapport E5, 43 sur 93, plus les 5 tâches d'E6).

## Ce qui est livré

| Tâche | Contenu | Branche (dernier commit) |
|---|---|---|
| E6.2 | Table `page_text` (un texte courant par bloc), configuration de recherche `french_unaccent`, index plein texte, trigger de cohérence, droits `SELECT`/`INSERT`/`UPDATE(is_current)` sans `DELETE` | `epic/E6-text` (66a0bfa) |
| E6.1a | Tâche `ingestion.recognize_page` abonnée à `PageArchived` ; texte natif des blocs `text` ; événement `PageTextUpdated` | `epic/E6-text` (e5fea54) |
| E6.1b | Couche texte des PDF (`pypdf`, processus séparé, délai 30 s), lecture de l'archive avec contrôle d'empreinte, plafond de 500 000 caractères (ADR 0040) | `task/E6.1b-pdf-text` (d2a9850) |
| E6.1c | OCR Tesseract des images et des PDF scannés, positions des mots dans un fichier chiffré `word_positions` (ADR 0041) | `task/E6.1c-ocr` (4aea5b7) |
| E6.1d | Transcription faster-whisper (modèle `small`, int8), mots horodatés dans le même fichier de positions ; `Dockerfile.ingest` complété (Tesseract, ffmpeg, modèle) (ADR 0042) | `task/E6.1d-whisper` (783da29) |
| E6.3a | Table `block_derivative`, miniature WebP 320 px, copie légère 1600 px, miniature de la première page d'un PDF, sans aucune métadonnée de l'original ; lecture du fichier scellé partagée (`SealedReader`) (ADR 0043) | `task/E6.3a-derivatives` (35b5d17) |
| E6.3b | Copie légère audio Opus 48 kbps par ffmpeg, jamais plus lourde que l'original, sans migration (ADR 0044) | `task/E6.3b-opus` (7532da4) |
| E6.4 | Commande `kimoko ingestion rerun`, événement `PageRecognitionRequested`, tâche `ingestion.rerun_ocr` : un moteur ou une version nouveaux ajoutent un texte courant, l'ancien reste (ADR 0045) | `task/E6.4-rerun-ocr` (6c037e9) |
| E6.5 | Lecture : `GET /pages/{id}/text` (texte courant par bloc, dérivés les plus récents) et `GET /pages/{id}/derived-files/{file_id}:download-url` (lien de 60 s, fichier de cette page seulement) ; brouillon 409, page retirée 404, lecture non journalisée ; aucune migration (ADR 0046) | `task/E6.5-read-text` (cf2f08e) |

Migrations de l'epic : `e6_2_private_page_text` et `e6_3a_private_block_derivative`, toutes deux réversibles. E6.1 à E6.1d, E6.3b, E6.4 et E6.5 n'en ont pas.

Fiches de recette : [RCT-E6-01](../recette/RCT-E6-01-texte-natif-d-une-page.md), [02](../recette/RCT-E6-02-texte-d-un-pdf.md), [03](../recette/RCT-E6-03-ocr-d-une-image-et-d-un-scan.md), [04](../recette/RCT-E6-04-transcription-d-un-enregistrement.md), [05](../recette/RCT-E6-05-miniatures-et-versions-legeres.md), [06](../recette/RCT-E6-06-copie-legere-opus.md), [07](../recette/RCT-E6-07-relancer-la-reconnaissance.md), [08](../recette/RCT-E6-08-lire-le-texte-reconnu.md). Toutes sont à jour et indexées, **aucune n'a été jouée**.

ADR : [0040](../adr/0040-texte-des-pdf-et-lecture-de-l-archive.md), [0041](../adr/0041-ocr-tesseract-des-images-et-des-pdf-scannes.md), [0042](../adr/0042-transcription-faster-whisper.md), [0043](../adr/0043-derives-miniatures-et-versions-legeres.md), [0044](../adr/0044-copie-legere-audio-opus.md), [0045](../adr/0045-relancer-la-reconnaissance-du-texte.md), [0046](../adr/0046-lire-le-texte-reconnu-et-les-derives.md), tous **proposés**, à accepter par Gael.

## Critères d'acceptation

| Critère | Vérifié par | Réserve |
|---|---|---|
| Un scan de test en français est retrouvé par un mot qu'il contient | `test_page_text_table.py` (recherche d'un mot sans accent dans `page_text` avec `french_unaccent`), `test_recognize_ocr.py` (image lue, texte enregistré) | **Le « retrouvé » est vérifié dans la base**, pas par l'endpoint de recherche, qui est E9. L'OCR est testé avec un moteur factice : Tesseract réel non exécuté ici. |
| Les positions permettent de surligner le mot dans la visionneuse | `test_recognize_ocr.py` (fichier de positions chiffré, lié à `page_text.layout_file_id`), `test_ocr.py` (les positions pointent dans le texte) | **Non livré côté affichage** : il n'y a pas de visionneuse. Les positions existent, sont chiffrées et se lisent par `GET /pages/{id}/derived-files/{file_id}:download-url` (`test_read_text_api.py`, contenu déchiffré servi). |
| Un audio de 2 min est transcrit avec horodatage par mot | `test_recognize_audio.py` (moteur factice : mots, début, fin, confiance), `test_transcription.py` | **Le vrai modèle n'a pas tourné** (ffmpeg absent) ; aucune durée de 2 min n'a été mesurée. Le test réel `slow` n'existe pas. |
| ⛔ Relancer l'OCR ne modifie ni `sealed_hash` ni les objets du bucket `archive` | `test_rerun_recognition.py` (état du sceau et du bucket identique avant et après, nouveau texte courant, ancien conservé), `test_recognize_page.py`, `test_recognize_ocr.py`, `test_recognize_audio.py`, `test_derivatives.py`, `test_derivatives_audio.py` (même comparaison) | — |

Contrôles propres à l'epic, tous couverts par des tests d'intégration : un objet altéré de l'archive n'est jamais indexé ni réduit et est signalé (`FixityFailed`) ; le journal et les événements ne contiennent que des identifiants (test canari sur le texte et sur les métadonnées) ; les fichiers dérivés sont chiffrés avec la clé de l'organisation ; aucune réponse n'est lisible d'une autre organisation.

## Écarts et limites à connaître

- **Aucun moteur réel exécuté** : sur le poste de développement, Tesseract et ffmpeg sont absents. 4 tests sont ignorés (3 transcription/OCR, 1 encodeur Opus réel). Le comportement réel (qualité de lecture, durée de transcription, sortie Opus) reste à mesurer, dans l'image ou sur un autre poste. La qualité sur le fonds réel est un risque déjà inscrit dans la roadmap.
- **Image `worker-ingest` jamais construite** (`make images` non lancé). Trois choses n'y sont pas vérifiées : l'installation de Tesseract et de sa langue française, la présence de `libopus` dans ffmpeg, et l'embarquement du modèle Whisper.
- **`WHISPER_MODEL_REVISION=main`** : la révision du modèle n'est pas épinglée sur un commit vérifié, ce qui rend la construction non reproductible.
- **Écart d'E6.1c découvert en E6.1d** : `Dockerfile.ingest` n'installait pas Tesseract, contrairement à ce que disait l'ADR 0041. Corrigé en E6.1d et noté dans l'ADR 0042.
- **Test instable `test_org_a_cannot_write_for_org_b[page]`** (erreur `page_sealed`) : il échoue aussi sur `epic/E5-archiving`, donc avant E6. Il a passé vert le 15/12 et échoué le 16/12 ; cause toujours inconnue. Sur E6.5, il a passé.
- **Échec `test_recognize_audio.py::test_the_journal_and_the_events_carry_identifiers_never_the_text`** (suite E6.5) : `RequestTimeTooSkewed` de MinIO après la veille du poste ; le test passe seul. Aucun défaut de code.
- **Limites de la lecture (ADR 0046)** : pas de `Range` sur `/files/content/{token}` (un audio se lit en entier, la recherche après 60 s est fragile) ; texte jusqu'à 500 000 caractères par bloc sans pagination ; la page retirée (404) n'a pas de test d'intégration avant E12.4. **Écart au pack** : les liens ne sont pas intégrés à `/text`, `API_SPECIFICATION.md` est aligné.
- **Défaut de test `test_orphan_sweep.py`** : le mot de passe aléatoire du compte de test peut commencer par un tiret, que l'outil `mc` lit comme une option. 4 erreurs lors de la suite d'E6.4 (aucune sur E6.5), 4 réussites en relance. Hors périmètre, non corrigé.
- **Copie audio plus lourde que l'original** : elle n'est pas gardée et le passage suivant la recalcule (l'idempotence repose sur une ligne enregistrée).
- **Pas de plafond de durée à l'encodage Opus**, seulement un délai de 600 s (ADR 0044).
- **Démonstration 🎬** (scan en français, audio de 2 min, texte surligné, écoute à partir d'un mot) : non jouée ; elle dépend en partie de la visionneuse.

## Reporté (avec sa tâche cible)

- **Visionneuse** : surlignage du mot, écoute à partir d'un mot, affichage des miniatures et des copies légères. L'endpoint de lecture existe (E6.5) ; reste le front, aucune tâche front n'est planifiée pour E6.5 (plan à présenter d'abord).
- **Purge des fichiers dérivés et de positions** lors d'un retrait ou d'un effacement cryptographique d'une page → E12 (leur clé contient l'identifiant de la page).
- **Index de recherche** : `search.index_page` réagit à `PageTextUpdated` → E9.
- **Endpoint d'administration de la relance** (au lieu de la commande en ligne) : seulement si le besoin apparaît.
- **Test réel `slow`** des moteurs, dans l'image ou en intégration continue.

## Pour clore l'epic

1. Ouvrir les PR dans l'ordre : E6.1b, E6.1c, E6.1d, E6.3a, E6.3b, E6.4, E6.5 (chacune vers `epic/E6-text`). Après chaque fusion en squash, fusionner `epic/E6-text` dans la branche suivante (`git checkout --ours` sur les conflits), sans réécrire l'historique.
2. Construire l'image `worker-ingest` (`make images`) et vérifier Tesseract (français), `libopus` et le modèle Whisper ; épingler `WHISPER_MODEL_REVISION` sur un commit vérifié.
3. Exécuter une fois les moteurs réels sur un scan français et un audio de 2 min, puis noter les durées et la qualité ici.
4. Décider du jalon du front de lecture (visionneuse), l'endpoint existant depuis E6.5.
5. Jouer les fiches RCT-E6-01 à 08 quand les démonstrations reprennent.
6. Accepter ou corriger les ADR 0040 à 0046.
7. Fusionner `epic/E6-text` dans `main`, sur décision de Gael, puis démarrer E7 (import) ou E9, sur instruction.
