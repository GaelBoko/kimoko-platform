# Module `ingestion`

Téléversements, antivirus, conversion, OCR, transcription, dérivés.

Livré en E3.3b : `domain/uploads.py` (usages, types et limites), `services/uploads.py` (`UploadService` : annonce, URL présignées de parts, reprise, assemblage), `router.py` (`/uploads`), table `upload`.

Phase 1. Structure : `docs/ARCHITECTURE.md` §6.1 ; façade : `api.py` (vide jusqu'à l'epic qui implémente le module). Événements émis et consommés : `docs/ARCHITECTURE.md` §4 et §11.
