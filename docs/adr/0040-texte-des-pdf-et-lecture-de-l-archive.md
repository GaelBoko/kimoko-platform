# 0040 — Texte des PDF d'une page archivée et lecture de l'archive

- Statut : proposé
- Date : 13/12/2026
- Tâche : E6.1b
- Règles concernées : H-20, INV-1, INV-6, DB-14 ; complète les ADR [0029](0029-representation-archivable-pdfa-et-outils.md), [0035](0035-noyau-du-scellement-manifeste-et-cle-de-page.md) et [0039](0039-verification-du-sceau-d-une-page.md)

## Contexte

E6.1b enregistre le texte de la couche texte des blocs `pdf` d'une page archivée. Le fichier est dans `archive`, chiffré sous la clé de la page ; un PDF est une entrée non fiable ; `page_text.search_vector` est un `tsvector` généré, limité à 1 Mio par PostgreSQL. Les trois premiers choix ont été validés par Gael le 13/12/2026.

## Décision

1. **Bibliothèque : `pypdf`** (BSD-3, Python pur). `pdfminer.six` est plus lourd ; PyMuPDF est sous licence AGPL. La lecture se fait dans **un processus séparé** (`spawn`), en nombre et en durée bornés (30 s par défaut), tué s'il dépasse : même schéma que le rendu PDF/A (ADR 0029).
2. **Plafond : 500 000 caractères par bloc.** Au-delà, le texte est coupé et l'entrée de journal porte `truncated: true`. Découper un long PDF en plusieurs lignes `page_text` casserait « un texte courant par bloc » (DB-14) et demanderait une migration : reporté.
3. **`quality_score` reste `NULL`** pour une couche texte : elle peut venir d'un ancien OCR médiocre, on ne peut pas le savoir. 1,0 est réservé au texte saisi (E6.1a) ; l'OCR calculera sa propre note (E6.1c).
4. **Lecture de l'archive** : la clé de la page est lue par `storage.PageKeys` (lecture seule de `page_key`, table écrite par `archiving`), car `ingestion` ne peut pas importer `archiving` (couches sœurs). Le fichier est lu par `FixityService.examine` et comparé à son empreinte : **un objet qui a changé n'est jamais indexé**, il est signalé comme tout écart d'intégrité (`FIXITY_FAILED`, `FixityFailed`).
5. **Erreurs** : un PDF scanné, chiffré par mot de passe, abîmé ou trop long à lire ne donne aucun texte, sans arrêter les autres blocs. Un magasin d'objets ou un service de clés injoignable fait échouer la tâche, qui est rejouée (idempotente).
6. **Moteur** : `pdf-text-layer`, version `pypdf-<version>/<révision>` : une autre version de la bibliothèque est une nouvelle exécution (`uq_page_text_run`).

## Options écartées

- **Extraire dans le worker, sans processus séparé** : un PDF malveillant pourrait bloquer ou saturer le worker `ingest`.
- **Un `page_text` par page du PDF** : migration et règle DB-14 à revoir ; à décider avec la recherche (E9).
- **Estimer la qualité d'une couche texte** (ratio de mots du dictionnaire) : heuristique fragile, non demandée.

## Conséquences (code, données, migration, réversibilité)

- Une dépendance (`pypdf`) dans l'image `kimoko-backend` et `kimoko-backend-ingest` ; aucune migration, aucun endpoint.
- `storage.api` expose `PageKeys`. La vérification du sceau (E5.8) lit toujours la clé par `archiving.repositories.seal` : à rapprocher plus tard.
- Un PDF scanné reste sans texte jusqu'à l'OCR (E6.1c).
