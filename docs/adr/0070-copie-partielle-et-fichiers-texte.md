# 0070 — Copie partielle et fichiers texte de la copie publique

- Statut : proposé
- Date : 23/12/2026
- Tâche : E11.2c2
- Règles concernées : R16, INV-8, INV-11, H-16 ; ADR 0029, 0067, 0068, 0069

## Contexte

La copie publique d'une page dont tous les blocs ne sont pas publiés doit être une **nouvelle page** : elle est rendue à partir des seuls blocs autorisés et porte la mention « Extrait — blocs publiés » (§9.13). Le PDF/A archivé d'une page contient ses blocs PDF en pièces jointes. La copie les retire (ADR 0067), donc ils doivent être servis à part. Le texte public et les positions de mots produits par E11.2b (ADR 0068) doivent aussi devenir des fichiers. L'ADR 0069 a livré la page entière et les blocs image ; cet ADR couvre le reste d'E11.2.

## Décision

1. **Mention de l'extrait dans le gabarit d'archivage.** `RenditionPage` reçoit un champ optionnel `excerpt` (`None` par défaut). Quand il est renseigné, `build_html` imprime la mention sous la ligne de date, avec la classe `meta` existante : aucun style n'est ajouté ni modifié. L'archivage ne renseigne jamais ce champ, donc le HTML d'une page archivée reste identique à l'octet près. La mise en page n'a ainsi qu'une seule source.
2. **Rendu partiel** (`PublicCopyMaker.partial_page`).
   - **Rendu** : `archiving.api.WeasyPrintRenderer` rend la page des seuls blocs gardés, avec un délai de 120 s. Ce n'est pas le délai de 10 s de l'aperçu (ADR 0029) : c'est une tâche de worker, et le premier rendu charge les polices.
   - **Nettoyage** : le résultat passe par `clean_pdf` (ADR 0069), qui retire les pièces jointes, le XMP et les propriétés du PDF/A-3b.
   - **Fichiers produits** : la copie et sa miniature ; `reused_archival_file` vaut faux.
   - **Garde** : une page sans mention est refusée.
3. **Libellés** (`publication/services/copy_labels.py`, H-16).
   - Ce sont ceux de l'archivage (`archiving.api.page_labels`), sauf le titre d'un bloc PDF : « Fichier PDF publié à part » (`publication.copy.pdf_block`).
   - La mention est « Extrait — blocs publiés » (`publication.copy.excerpt`). Les deux clés existent en `fr` et en `en`.
   - **Écart mineur au plan** : `archiving.api` expose `page_labels` et les types du rendu (`RenditionPage`, `RenditionBlock`, `RenditionFile`, `PageLabels`, `RenditionError`), et publication remplace un seul libellé.
4. **PDF d'un bloc gardé** (`PublicCopyMaker.pdf_block`) : il est nettoyé par `clean_pdf` et servi à part. Il donne un fichier `public_copy` rattaché au bloc (`block_id`) et sa miniature.
5. **Fichiers texte** (`PublicCopyMaker.text_files`), faits à partir de la `PageCopy` d'E11.2b :
   - `public_text` en `text/plain; charset=utf-8` ;
   - `word_positions` en `application/json`, JSON trié et compact, comme les positions d'ingestion (ADR 0041) ; pas le JSON canonique de `core.hashing`, qui refuse les secondes décimales d'une transcription (ADR 0042). Pas de fichier quand la page n'a pas de positions.
6. **Contrôles rejoués** :
   - **PDF et images** : `security.formats` et `hidden_metadata.strip` sont rejoués sur eux seuls. Un fichier texte serait refusé par `security.formats`, car son type n'est pas un média accepté. Comme il est fait de nos propres chaînes, il ne peut porter aucune métadonnée cachée.
   - **Fichiers texte** : leur type doit être exactement le type attendu (`TEXT_MEDIA_TYPES`), sinon `security.formats` répond `failed`.
   - **Empreinte** : elle est recalculée sur tous les fichiers. Seul `passed` laisse partir la copie (INV-11).

### Point validé pour E11.3

`public_representation` n'a pas de colonne `block_id`. Les médias de bloc (images de l'ADR 0069, PDF de blocs) ne peuvent donc pas y être rattachés à leur bloc, alors que H-23 a besoin de toutes les clés pour supprimer une copie. La migration d'E11.3 ajoutera `block_id uuid NULL`, avec une clé étrangère composite `(block_id, organization_id)` vers `block`. E11.2c2 n'écrit rien en base.

## Options écartées

- **Un second gabarit HTML dans publication** : deux mises en page à tenir alignées, et un risque d'écart avec la page archivée.
- **Ajouter un style pour la mention** : changerait le HTML de toute page archivée rendue à nouveau.
- **Le libellé d'archivage « Fichier PDF joint à cette page »** dans la copie : faux, puisque la pièce jointe est retirée.
- **Rejouer les deux règles sur les fichiers texte** : `security.formats` les refuserait toujours, et `hidden_metadata.strip` n'a rien à y lire.
- **Ajouter `block_id` dès E11.2c2** : la tâche n'écrit rien en base ; la colonne arrive avec son premier usage.

## Conséquences (code, données, migration, réversibilité)

- **Code** :
  - `archiving` : le champ `excerpt` et de nouveaux exports de `archiving.api` ;
  - `publication` : `partial_page`, `pdf_block`, `text_files` et `public_copy_labels` ;
  - `copy_files` : `TEXT_MEDIA_TYPES` et un rejeu limité aux PDF et aux images ;
  - deux clés i18n.
- **Données** : aucune.
- **Migration** : aucune ici. La colonne `public_representation.block_id` arrive en E11.3.
- **Réversibilité** : simple ; le champ `excerpt` est optionnel et n'est jamais renseigné par l'archivage.
