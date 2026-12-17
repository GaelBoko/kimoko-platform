# 0046 — Lire le texte reconnu et les dérivés d'une page archivée

- Statut : proposé
- Date : 16/12/2026
- Tâche : E6.5
- Règles concernées : INV-4, INV-5, H-02, H-20 ; complète les ADR [0040](0040-texte-des-pdf-et-lecture-de-l-archive.md), [0041](0041-ocr-tesseract-des-images-et-des-pdf-scannes.md) et [0043](0043-miniatures-et-versions-legeres.md)

## Contexte

E6.1 à E6.4 écrivent le texte reconnu (`page_text`) et les dérivés (`block_derivative`), mais rien ne les lit. `API_SPECIFICATION.md` prévoyait `GET /pages/{id}/text` avec « positions (URL présignée) ». Les cinq choix suivants ont été validés par Gael le 16/12/2026.

## Décision

1. **Deux endpoints**, dans `ingestion`, droit `document.read` vérifié par `documents.api.require_archived_page` : `GET /pages/{id}/text` (par bloc, dans l'ordre : texte courant avec moteur, version, qualité, texte, identifiant du fichier de positions ; dérivés les plus récents avec identifiant, type de média, taille) et `GET /pages/{id}/derived-files/{file_id}:download-url` (lien de 60 s par `FileDownloads.issue`). Le lien n'est délivré que pour un fichier de positions ou un dérivé de **cette** page, sinon 404. **Écart au pack** : les liens ne sont pas intégrés à `/text` mais demandés un à un ; `API_SPECIFICATION.md` est aligné.
2. **Brouillon** : `409 PAGE_NOT_ARCHIVED`. **Page retirée** : 404 (contenu en quarantaine, H-02) ; `require_archived_page` reçoit `withdrawn_is_missing`.
3. **Pas de `recognized_text` dans `GET /pages/{id}`** : `documents` ne doit pas connaître `ingestion`. `text: null` veut dire « pas encore reconnu, ou rien à lire ».
4. **Lecture non journalisée** : ce sont des dérivés, pas des originaux (`FILE_ACCESSED` ne vaut que pour un original).
5. Aucune migration.

## Options écartées

- **URL intégrées à `/text`** : des liens de 60 s émis pour des fichiers que le lecteur n'ouvrira pas, une entrée de journal potentielle par fichier.
- **Texte dans la fiche de la page** : dépendance de `documents` vers `ingestion`.

## Conséquences (code, données, migration, réversibilité)

- Limites connues : pas de `Range` sur `/files/content/{token}` (audio lu en entier, recherche après 60 s fragile) ; texte jusqu'à 500 000 caractères par bloc sans pagination.
- Le front n'est pas touché ; `make openapi` régénère `contracts/` et le client TypeScript.
- Réversible : lecture seule.
