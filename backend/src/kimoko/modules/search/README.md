# Module `search`

Recherche privée plein texte (puis hybride en phase 2).

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py`.

E9.1 : `SearchBackend` (`services/backend.py`) et `PostgresFtsBackend` : une seule requête SQL, les droits
venant de `documents` en sous-requêtes (`readable_document_ids`, `visible_draft_page_ids`), jamais
appliqués après le classement ni le comptage (INV-4). Lecture de `page_text` (pages archivées) et de
`block.text_plain` (brouillons de l'utilisateur). Aucune écriture, aucun journal, aucune tâche
d'indexation (`search_vector` est une colonne générée). ADR 0054. 
E9.2 : `GET /api/v1/search` (`router.py`, `services/search.py`) : curseur lié à l'appelant, à `q` et aux filtres, citation, aucun journal. Dépend aussi de `identity` (ADR 0055).
