# Module `documents`

Documents, pages et blocs en construction, réordonnancement, contributeurs invités.

Livré en E4.2 : `domain/documents.py` (slug, champs), `policies.py` (`DocumentRule` : lecture et mise à jour, brouillons réservés à l'auteur et aux invités, DOM-12), `services/documents.py` (`DocumentService` : création, liste, détail, modification avec ETag), `router.py` (`/documents`).

Livré en E4.3 : `domain/pages.py` (dates, réordonnancement), `PageDraftRule` et `draft_visibility`, `services/pages.py` (`PageService` : liste, lecture, ajout, modification, suppression, `pages:reorder`).

Livré en E8.3 : `domain/timeline.py` (période `from`/`to`, position du curseur), `services/timeline.py` (`TimelineService` : `GET /documents/{id}/timeline`, pages archivées datées puis non datées).

Livré en E8.4 : `domain/continuation.py` (refus de cycle), `repositories/documents.py` (`continuation_chain`, `followers`, `read_ref`, verrou consultatif), `continues` et `followed_by` au détail du document, trigger `trg_document_continuation_org` complété (DOM-02, ADR 0053).

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py` (vide jusqu'à l'epic qui implémente le module). Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.
