# 0033 — Aperçu d'archivage : jeton, lien, plafond de taille, orphelins

- Statut : proposé
- Date : 09/12/2026
- Tâche : E5.3
- Règles concernées : R5, INV-4, INV-6, INV-11, ADR 0029, ADR 0031

## Contexte

`API_SPECIFICATION.md` §9.1 fixe l'aperçu et son jeton mais laisse ouverts le contenu de `draft_hash`, les champs du jeton, la durée du lien, le comptage des pages, le plafond de taille et le sort des aperçus non confirmés. `CLAUDE.md` §10.3 limite par ailleurs les liens de fichiers privés à 60 s.

## Décision

1. **`draft_hash`** : SHA-256 d'un JSON canonique (clés triées, UTF-8) des métadonnées de la page, des blocs dans l'ordre (texte, empreinte de fichier, légende, langue, sensibilité, sources avec localisateur) et des consentements applicables avec leur validité du jour. Il exclut les horodatages, l'état de l'analyse antivirus (rejoué à l'archivage) et les noms affichés. Il n'est pas écrit dans `page.draft_hash` par l'aperçu.
2. **Jeton** : HS256, secret rotatif `ACTION_TOKEN_HMAC_KEY_FILE` (première ligne signe, toutes vérifient, `kid` dans l'en-tête), 15 minutes. Champs : `iss`, `purpose` (`archive`), `org`, `uid`, `page_id`, `draft_hash`, `preview_sha256`, `preview_file_id`, `iat`, `exp`. Le `purpose` empêche de réutiliser un jeton pour une autre action. Aucun contenu documentaire.
3. 🟡 **Lien de l'aperçu : 10 minutes** (spec §9.1), au lieu des 60 s des fichiers privés : l'auteur relit le PDF avant de confirmer. Écart assumé à `CLAUDE.md` §10.3, limité à ce lien (paramètre `ttl` de `FileDownloads.issue`). La lecture reste journalisée (`FILE_ACCESSED`, rôle `archival_rendition`).
4. **`page_count`** compté par le moteur de rendu (`Rendition`), sans dépendance de lecture de PDF.
5. **Plafond** `ARCHIVE_MAX_PAGE_BYTES`, **200 Mio par défaut, non mesuré** : somme des tailles en clair des fichiers, refusée avant tout déchiffrement (`413 PAGE_TOO_LARGE`). Les 500 Mio de l'ADR 0031 ne tiennent pas en mémoire pour un rendu dans un conteneur à 1 Go ; la valeur sera confirmée ou révisée par une mesure (100, 200, 500 Mio) avant l'archivage réel (E5.4).
6. **Pas de journal métier pour l'aperçu** : aucun état ne change ; une entrée par aperçu noierait le journal. Seul `FILE_ACCESSED` est inscrit à la lecture du PDF.
7. **Aperçus orphelins** : un aperçu non confirmé laisse un objet chiffré dans `working` et sa ligne `file_object`. Le rendu n'étant pas reproductible à l'octet près (ADR 0029), deux aperçus ne partagent pas d'objet. Balayage en E5.7 (ADR 0028).
8. La représentation n'est produite que si `files_clean` et `at_least_one_block` sont `passed` ; sinon `pdfa_valid` = `skipped` (INV-11).
9. Le module `archiving` dépend de `identity` (`access_policy`), comme `documents` et `ingestion` : `ARCHITECTURE.md` §5.1 et `check_module_boundaries.py` mis à jour.

## Options écartées

- **Lien de 60 s** : trop court pour relire un PDF de plusieurs pages ; un second endpoint de réémission aurait été nécessaire.
- **Écrire `draft_hash` dans la page à l'aperçu** : écriture métier dans un aperçu qui n'en fait aucune.
- **Compter les pages avec une bibliothèque PDF** : dépendance de plus.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. Le plafond est un réglage.
- E5.4 vérifie le jeton (`purpose`, utilisateur, organisation), recalcule `draft_hash` (`ARCHIVE_TOKEN_STALE`) et scelle le fichier `preview_file_id`.
- Le limiteur de 30 aperçus par minute reste à poser (la configuration existe).
