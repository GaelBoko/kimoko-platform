# 0049 — Import : garde contre les macros avant LibreOffice, évènements de conversion, représentation de l'import

- Statut : proposé
- Date : 17/12/2026
- Tâche : E7.2c
- Règles concernées : R11, R12, INV-1, INV-5, INV-6, INV-11, H-20, H-38, SEC-07, SEC-09 ; complète les ADR [0047](0047-import-etats-et-un-import-actif-par-document.md) et [0048](0048-conversion-des-imports-libreoffice-seul.md)

## Contexte

E7.2c branche les fournisseurs d'E7.2b à de vrais fichiers. Le blocage des macros de LibreOffice n'a jamais pu être démontré (ADR 0048, « Limite constatée »). Il faut aussi fixer les échanges entre `ingestion` (couches sœurs, D2) et `archiving`, et ce que sont les fichiers « représentation » d'un import. Gael a validé le plan le 17/12/2026.

## Décision

1. **Garde contre les macros, avant LibreOffice** (`ingestion/domain/macros.py`, exécutée dans un processus du pool, `_conversion_worker.check_no_macros`). Un fichier bureautique qui porte une macro n'est jamais ouvert : l'import échoue avec `macros_present` (INV-11 : un doute n'est pas un succès). Elle cherche les endroits où vivent les macros, sans rien exécuter :
   - OOXML : partie `vbaProject.bin`, feuilles macro Excel 4 (`macrosheets/`), `vbaData.xml` ;
   - ODF : dossiers `Basic/` et `Scripts/`, évènement lié à un script (`script:event-listener`) dans `content.xml`, `styles.xml` ou `settings.xml` ;
   - formats anciens (`doc`, `xls`, `ppt`) : entrée `_VBA_PROJECT`, `_VBA_PROJECT_CUR`, `VBA` ou `Macros` dans le répertoire du fichier composé (cherchée aux emplacements d'une entrée de répertoire, pas dans tout l'octet : un texte qui dit « Macros » n'est pas refusé).
   Un fichier qui n'est ni ZIP ni fichier composé est `unreadable`. **Limites connues** : une macro Excel 4 dans un `.xls` (feuille de macros BIFF) n'est pas détectée ; une liaison de script dans une autre partie XML d'un ODF non plus. Le profil sans macros de l'image (ADR 0048) reste en place comme seconde barrière, sans preuve. Coût : des `.doc` ou `.xls` légitimes avec macros sont refusés. Isolée dans un module pur : la retirer ou l'assouplir se décide par un ADR.
2. **Évènements** (identifiants, nombres, versions d'outils, jamais de contenu) :
   - `ImportUploaded` (`archiving`) : `imported_file_id`, `document_id`, `original_file_id`, `original_format`. Émis par E7.3 dans la transaction qui fait passer l'import de `scanning` à `converting`. Ici, seulement la classe et son contrat.
   - `ImportConverted` (`ingestion`) : `imported_file_id`, `page_count`, `conversion_engine`, `rendition_file_id`, `page_rendition_file_ids`, `page_preview_file_ids` (deux tuples de même longueur, la page `i + 1` en position `i`). Pour 1 000 pages : environ 75 Ko dans l'outbox.
   - `ImportConversionFailed` (`ingestion`) : `imported_file_id`, `error_code`.
   `ingestion.convert_import` (queue `ingest`) écoute `ImportUploaded` par son nom (`event_class`) ; `archiving.on_import_converted` et `archiving.on_import_conversion_failed` écoutent les deux autres. Aucun import direct entre les deux modules.
3. **Un fichier qui ne se convertit pas est un résultat, pas une panne** : `ConversionError` donne `ImportConversionFailed(error_code)` et la tâche réussit. Un magasin ou un service de clés injoignable fait échouer la tâche, qui est rejouée (5 essais). Un original altéré, absent ou d'une autre organisation : `original_unavailable`.
4. **Rien n'est écrit avant que tout soit converti** : un échec ne laisse ni objet ni enregistrement. Les pages (`working`, rôle `import_rendition`) et les miniatures (`derivatives`, rôle `thumbnail`) sont chiffrées avec la clé de l'organisation, sous des clés par contenu (`{org}/{import}/{rôle}/{sha256}.{ext}`) : un rejeu retrouve les mêmes fichiers. Ils sont déclarés `clean` : ils viennent d'un fichier déjà `clean`, comme les dérivés d'E6.3a.
5. **Représentation de l'import entier** (`rendition_file_id`, obligatoire dès `awaiting_review`) : le PDF converti pour un document bureautique ; pour un PDF, une image ou un ZIP, une copie de l'original tel quel avec le rôle `import_rendition`. Le PDF/A reste produit page par page à l'archivage (ADR 0029).
6. **Côté `archiving`** (`services/import_results.py`, `repositories/imports.py`) : l'import doit être `converting`. Les aperçus sont insérés, l'import passe `awaiting_review` (ou `failed`), une entrée de journal `IMPORT_CONVERTED` ou `IMPORT_CONVERSION_FAILED` (identifiants, nombre de pages, moteur, code) est écrite dans la même transaction. Un résultat pour un import qui n'est plus `converting` est ignoré : aucune écriture. Aucune page n'est créée ni touchée (INV-1).
7. **`conversion_engine`** : outils réellement utilisés, par exemple `libreoffice-7.4.7.2 + pypdf-7.3.1 + pypdfium2-… + pillow-…`.

## Options écartées

- **Se fier au seul profil LibreOffice** : non démontré.
- **Convertir en neutralisant les macros** (les retirer du fichier) : modifier un fichier de l'extérieur, et l'outil de nettoyage (mat2, ADR 0048) est écarté.
- **Un dépôt dans `ingestion` pour les tables d'import** : contredit ARCHITECTURE (ADR 0047).
- **Une table des pages converties dans `ingestion`** au lieu des tuples d'identifiants : une migration de plus pour une liste qui tient dans l'évènement.

## Conséquences (code, données, migration, réversibilité)

- Aucune migration. Deux opérations de journal ajoutées au catalogue (DOMAIN_MODEL §12). Les évènements sont documentés dans DOMAIN_MODEL §11 et ARCHITECTURE §11.
- La conversion s'exécute dans la transaction du handler (comme la reconnaissance de texte d'E6) : la base reste ouverte pendant la conversion, au plus la durée limite de l'organisation (300 s par défaut).
- À mesurer : mémoire d'un gros ZIP ou d'un gros PDF (le découpage duplique les ressources partagées entre pages).
- Réversible : retirer la garde (un module et un appel) ou les handlers.
